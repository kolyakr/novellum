import os
import json
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel
from dotenv import load_dotenv

from langchain_core.messages import HumanMessage
from core.graph import graph
from core.agents import compute_state_at
from core.state_extractor import extract_state_diff
from core.obsidian_sync import parse_markdown_file, write_markdown_file, append_chronology_event
from core.retrieval.semantic import SemanticRetriever
from core.retrieval.fusion import HybridRetriever
import qdrant_client
from qdrant_client import models
from pathlib import Path

load_dotenv()

from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="Novellum Narrative & Memory Engine API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class GenerateRequest(BaseModel):
    prompt: str
    timeline_position: float
    active_chapter: int
    tension_score: float = 0.5
    active_characters: List[str] = []

class QueryRequest(BaseModel):
    query: str
    timeline_position: float

class RetconRequest(BaseModel):
    edit_timeline: float
    new_text: str



@app.post("/generate")
def generate_prose(req: GenerateRequest):
    """
    Executes the multi-agent writing loop inside LangGraph.
    """
    inputs = {
        "messages": [HumanMessage(content=req.prompt)],
        "timeline_position": req.timeline_position,
        "active_chapter": req.active_chapter,
        "user_prompt": req.prompt,
        "tension_score": req.tension_score,
        "active_characters": req.active_characters,
        "query_type": "prose generation",
        "iteration_count": 0,
        "lore_conflicts": [],
        "working_memory": "",
        "tool_history": [],
        "retrieved_lore": [],
        "retrieved_scenes": []
    }
    
    try:
        res = graph.invoke(inputs)
        return {
            "draft": res.get("narrative_draft"),
            "final_output": res.get("final_output"),
            "conflicts": res.get("lore_conflicts"),
            "iteration_count": res.get("iteration_count")
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Generation failed: {str(e)}")

@app.post("/query")
def query_lore(req: QueryRequest):
    """
    Executes a continuity QA search across the event log and wiki vault.
    """
    inputs = {
        "messages": [HumanMessage(content=req.query)],
        "timeline_position": req.timeline_position,
        "query_type": "qa query",
        "working_memory": "",
        "tool_history": []
    }
    
    try:
        res = graph.invoke(inputs)
        final_msg = res["messages"][-1]
        return {
            "answer": final_msg.content,
            "history": res.get("tool_history")
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"QA Query failed: {str(e)}")

@app.post("/retcon")
def execute_retcon(req: RetconRequest, background_tasks: BackgroundTasks):
    """
    Triggers a cascading memory rebuild. Wipes future vectors/logs, commits the retcon, 
    and sequentially replays state extractions for subsequent pages.
    """
    db_path = os.environ.get("DB_PATH")
    collection_name = os.environ.get("COLLECTION_NAME", "frankenstein")
    path_to_state_store = os.environ.get("PATH_TO_STATE_STORE")
    wiki_root = os.environ.get("WIKI_ROOT_DIR")

    if not db_path or not os.path.exists(db_path) or not path_to_state_store:
        raise HTTPException(status_code=400, detail="Database or state store paths not configured.")


    client = qdrant_client.QdrantClient(path=db_path)
    try:
        points, _ = client.scroll(
            collection_name=collection_name,
            scroll_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="timeline_position",
                        range=models.Range(gte=req.edit_timeline),
                    )
                ]
            ),
            limit=1000,
            with_payload=True,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to scroll subsequent points: {str(e)}")


    points.sort(key=lambda p: p.payload.get("timeline_position", 0.0))
    

    subsequent_drafts = []
    for p in points:
        t_pos = p.payload.get("timeline_position", 0.0)
        if t_pos > req.edit_timeline:
            subsequent_drafts.append({
                "text": p.payload.get("text", ""),
                "timeline_position": t_pos,
                "chapter": p.payload.get("chapter", 1),
                "characters": p.payload.get("characters", [])
            })


    try:
        client.delete(
            collection_name=collection_name,
            points_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="timeline_position",
                        range=models.Range(gte=req.edit_timeline),
                    )
                ]
            )
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to wipe future vectors: {str(e)}")


    with open(path_to_state_store, "r", encoding="utf-8") as f:
        lines = [json.loads(line) for line in f if line.strip()]
        
    retained_lines = [l for l in lines if l.get("timeline_position", 0.0) < req.edit_timeline]
    
    with open(path_to_state_store, "w", encoding="utf-8") as f:
        for line in retained_lines:
            f.write(json.dumps(line) + "\n")


    background_tasks.add_task(
        rebuild_timeline_cascade,
        edit_timeline=req.edit_timeline,
        new_text=req.new_text,
        subsequent_drafts=subsequent_drafts,
        db_path=db_path,
        collection_name=collection_name,
        path_to_state_store=path_to_state_store,
        wiki_root=wiki_root
    )

    return {"status": "retcon_initiated", "future_scenes_scrolled": len(subsequent_drafts)}




def rebuild_timeline_cascade(
    edit_timeline: float,
    new_text: str,
    subsequent_drafts: List[Dict[str, Any]],
    db_path: str,
    collection_name: str,
    path_to_state_store: str,
    wiki_root: Optional[str]
):
    """
    Sequentially processes the retcon draft and rebuilds all subsequent scenes.
    """
    wiki_path = Path(wiki_root) if wiki_root else None
    

    rebuild_queue = [{
        "text": new_text,
        "timeline_position": edit_timeline,
        "chapter": 1,
        "characters": []
    }] + subsequent_drafts

    for item in rebuild_queue:
        pos = item["timeline_position"]
        draft = item["text"]
        

        world_state = compute_state_at(pos)
        relationships = sorted(list(world_state.active_relationships))
        

        try:
            diff = extract_state_diff(
                draft_text=draft,
                characters=list(world_state.characters),
                locations=list(world_state.locations),
                items=list(world_state.items),
                active_relationships=relationships,
                previous_context=""
            )
        except Exception:
            diff = WorldStateDiff(events=["Cascaded rebuild error."], property_updates=[], relationship_updates=[])


        if wiki_path and wiki_path.exists():

            for p in diff.property_updates:
                for folder in ["characters", "locations", "items"]:
                    sanitized = p.entity.strip().replace(" ", "_").replace("'", "")
                    potential = wiki_path / folder / f"{sanitized}.md"
                    if potential.exists():
                        metadata, zones, chronology, desc = parse_markdown_file(potential)
                        metadata[p.attribute] = p.value
                        write_markdown_file(potential, metadata, zones["author_notes"] or "", zones["ai_lore"] or "", chronology, p.entity, desc)
                        break

            for r in diff.relationship_updates:
                sanitized_subj = r.subject.strip().replace(" ", "_").replace("'", "")
                sanitized_tgt = r.target.strip().replace(" ", "_").replace("'", "")
                
                if r.predicate == "LOCATED_IN":
                    potential = wiki_path / "characters" / f"{sanitized_subj}.md"
                    if potential.exists():
                        metadata, zones, chronology, desc = parse_markdown_file(potential)
                        if r.operation == "add":
                            metadata["last_seen"] = f"[[{sanitized_tgt}]]"
                        elif r.operation == "remove" and metadata.get("last_seen") == f"[[{sanitized_tgt}]]":
                            metadata["last_seen"] = None
                        write_markdown_file(potential, metadata, zones["author_notes"] or "", zones["ai_lore"] or "", chronology, r.subject, desc)
                elif r.predicate == "POSSESSES":
                    potential = wiki_path / "items" / f"{sanitized_tgt}.md"
                    if potential.exists():
                        metadata, zones, chronology, desc = parse_markdown_file(potential)
                        if r.operation == "add":
                            metadata["owner"] = f"[[{sanitized_subj}]]"
                        elif r.operation == "remove" and metadata.get("owner") == f"[[{sanitized_subj}]]":
                            metadata["owner"] = None
                        write_markdown_file(potential, metadata, zones["author_notes"] or "", zones["ai_lore"] or "", chronology, r.target, desc)
                elif r.predicate == "ALLIED_WITH":
                    potential = wiki_path / "characters" / f"{sanitized_subj}.md"
                    if potential.exists():
                        metadata, zones, chronology, desc = parse_markdown_file(potential)
                        allies = metadata.get("allies", [])
                        if not isinstance(allies, list):
                            allies = [allies]
                        link = f"[[{sanitized_tgt}]]"
                        if r.operation == "add" and link not in allies:
                            allies.append(link)
                        elif r.operation == "remove" and link in allies:
                            allies.remove(link)
                        metadata["allies"] = allies
                        write_markdown_file(potential, metadata, zones["author_notes"] or "", zones["ai_lore"] or "", chronology, r.subject, desc)


            for event in diff.events:
                for r in diff.relationship_updates:
                    for entity in [r.subject, r.target]:
                        for folder in ["characters", "locations", "items"]:
                            sanitized = entity.strip().replace(" ", "_").replace("'", "")
                            potential = wiki_path / folder / f"{sanitized}.md"
                            if potential.exists():
                                append_chronology_event(potential, pos, event)


        semantic = SemanticRetriever(db_path=db_path)
        payload = {
            "text": draft,
            "timeline_position": pos,
            "chapter": item.get("chapter", 1),
            "characters": item.get("characters", [])
        }
        semantic.ingest(payload, collection_name=collection_name)


        world_state.apply_diff(diff.model_dump())
        response_record = {
            "iteration": 0,
            "timeline_position": pos,
            "response": draft,
            "parsed_json": diff.model_dump(),
            "parse_error": None,
            "current_state": {
                "characters": sorted(list(world_state.characters)),
                "locations": sorted(list(world_state.locations)),
                "items": sorted(list(world_state.items)),
                "active_relationships": sorted([list(rel) for rel in world_state.active_relationships])
            }
        }
        with open(path_to_state_store, "a", encoding="utf-8") as f:
            f.write(json.dumps(response_record) + "\n")


    lexical_index_dir = os.environ.get("LEXICAL_INDEX_DIR")
    if lexical_index_dir:
        try:
            retriever = HybridRetriever(db_path=db_path)
            retriever.sync_lexical_index(collection_name)
            retriever.lexical.save(lexical_index_dir)
        except Exception as e:
            print(f"Post-retcon BM25 Sync error: {e}")
            
    print("Cascading retcon rebuild complete!")


@app.get("/scenes")
def get_scenes():
    db_path = os.environ.get("DB_PATH")
    collection_name = os.environ.get("COLLECTION_NAME", "novellum_vault")
    if not db_path or not os.path.exists(db_path):
        return []
    try:
        client = qdrant_client.QdrantClient(path=db_path)
        points, _ = client.scroll(
            collection_name=collection_name,
            limit=1000,
            with_payload=True,
            with_vectors=False
        )
        points.sort(key=lambda p: p.payload.get("timeline_position", 0.0))
        return [p.payload for p in points if p.payload]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/timeline")
def get_timeline_log():
    path = os.environ.get("PATH_TO_STATE_STORE")
    if not path or not os.path.exists(path):
        return []
    logs = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                logs.append(json.loads(line))
    return logs


@app.get("/entities/{folder}")
def get_entities_list(folder: str):
    wiki_root = os.environ.get("WIKI_ROOT_DIR")
    if not wiki_root or not os.path.exists(wiki_root):
        return []
    dir_path = Path(wiki_root) / folder
    if not dir_path.exists() or not dir_path.is_dir():
        return []
    
    files = list(dir_path.glob("*.md"))
    entities = []
    for f in files:
        with open(f, "r", encoding="utf-8") as file:
            content = file.read()
        entities.append({
            "name": f.stem.replace("_", " "),
            "content": content
        })
    return entities

