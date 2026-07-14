import os
import json
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Literal, Tuple
from dotenv import load_dotenv

from langgraph.graph import StateGraph, START, END
from langgraph.prebuilt import ToolNode

from core.schemas import AgentState, WorldStateDiff, Conflict
from core.agents import (
    classifier, qa_query, researcher, writer, reconciler, critic,
    ALL_TOOLS, compute_state_at
)
from core.obsidian_sync import (
    parse_markdown_file, write_markdown_file, append_chronology_event
)
from core.retrieval.semantic import SemanticRetriever
from core.retrieval.fusion import HybridRetriever

load_dotenv()


def commit_node(state: AgentState) -> Dict[str, Any]:
    """
    Transactionally applies world state diffs, updates Qdrant, updates Obsidian, 
    and logs changes to the chronological state store.
    """
    timeline_pos = state["timeline_position"]
    draft = state["narrative_draft"]
    

    diff_data = json.loads(state["working_memory"])
    diff = WorldStateDiff(**diff_data)
    

    wiki_root = os.environ.get("WIKI_ROOT_DIR")
    if wiki_root and os.path.exists(wiki_root):
        wiki_path = Path(wiki_root)
        

        def ensure_entity_sheet(name: str, predicate_type: str = "character") -> Path:
            folder = "characters"
            if predicate_type == "LOCATED_IN":
                folder = "locations"
            elif predicate_type == "POSSESSES":
                folder = "items"
                
            sanitized = name.strip().replace(" ", "_").replace("'", "")
            file_path = wiki_path / folder / f"{sanitized}.md"
            
            if not file_path.exists():
                write_markdown_file(
                    file_path=file_path,
                    metadata={"name": name, "status": "intact" if folder != "characters" else "alive"},
                    author_notes="",
                    ai_lore="",
                    chronology=[],
                    title=name,
                    description=f"AI initialized {predicate_type} sheet."
                )
            return file_path


        for r in diff.relationship_updates:
            ensure_entity_sheet(r.subject, "character")
            ensure_entity_sheet(r.target, r.predicate)
            

        for p in diff.property_updates:

            found = False
            for folder in ["characters", "locations", "items"]:
                sanitized = p.entity.strip().replace(" ", "_").replace("'", "")
                potential = wiki_path / folder / f"{sanitized}.md"
                if potential.exists():
                    metadata, zones, chronology, desc = parse_markdown_file(potential)
                    metadata[p.attribute] = p.value
                    write_markdown_file(potential, metadata, zones["author_notes"] or "", zones["ai_lore"] or "", chronology, p.entity, desc)
                    found = True
                    break
            if not found:

                p_file = ensure_entity_sheet(p.entity, "character")
                metadata, zones, chronology, desc = parse_markdown_file(p_file)
                metadata[p.attribute] = p.value
                write_markdown_file(p_file, metadata, zones["author_notes"] or "", zones["ai_lore"] or "", chronology, p.entity, desc)


        for r in diff.relationship_updates:



            sanitized_subj = r.subject.strip().replace(" ", "_").replace("'", "")
            sanitized_tgt = r.target.strip().replace(" ", "_").replace("'", "")
            
            if r.predicate == "LOCATED_IN":

                found_path = ensure_entity_sheet(r.subject, "character")
                metadata, zones, chronology, desc = parse_markdown_file(found_path)
                if r.operation == "add":
                    metadata["last_seen"] = f"[[{sanitized_tgt}]]"
                elif r.operation == "remove" and metadata.get("last_seen") == f"[[{sanitized_tgt}]]":
                    metadata["last_seen"] = None
                write_markdown_file(found_path, metadata, zones["author_notes"] or "", zones["ai_lore"] or "", chronology, r.subject, desc)
                
            elif r.predicate == "POSSESSES":

                found_path = ensure_entity_sheet(r.target, "POSSESSES")
                metadata, zones, chronology, desc = parse_markdown_file(found_path)
                if r.operation == "add":
                    metadata["owner"] = f"[[{sanitized_subj}]]"
                elif r.operation == "remove" and metadata.get("owner") == f"[[{sanitized_subj}]]":
                    metadata["owner"] = None
                write_markdown_file(found_path, metadata, zones["author_notes"] or "", zones["ai_lore"] or "", chronology, r.target, desc)
                
            elif r.predicate == "ALLIED_WITH":
                found_path = ensure_entity_sheet(r.subject, "character")
                metadata, zones, chronology, desc = parse_markdown_file(found_path)
                allies = metadata.get("allies", [])
                if not isinstance(allies, list):
                    allies = [allies]
                link = f"[[{sanitized_tgt}]]"
                if r.operation == "add" and link not in allies:
                    allies.append(link)
                elif r.operation == "remove" and link in allies:
                    allies.remove(link)
                metadata["allies"] = allies
                write_markdown_file(found_path, metadata, zones["author_notes"] or "", zones["ai_lore"] or "", chronology, r.subject, desc)


        for event in diff.events:

            for r in diff.relationship_updates:
                for entity in [r.subject, r.target]:
                    for folder in ["characters", "locations", "items"]:
                        sanitized = entity.strip().replace(" ", "_").replace("'", "")
                        potential = wiki_path / folder / f"{sanitized}.md"
                        if potential.exists():
                            append_chronology_event(potential, timeline_pos, event)
            for p in diff.property_updates:
                for folder in ["characters", "locations", "items"]:
                    sanitized = p.entity.strip().replace(" ", "_").replace("'", "")
                    potential = wiki_path / folder / f"{sanitized}.md"
                    if potential.exists():
                        append_chronology_event(potential, timeline_pos, event)


    db_path = os.environ.get("DB_PATH")
    collection_name = os.environ.get("COLLECTION_NAME", "frankenstein")
    if db_path and os.path.exists(db_path):
        semantic = SemanticRetriever(db_path=db_path)
        payload = {
            "text": draft,
            "timeline_position": timeline_pos,
            "chapter": state.get("active_chapter", 1),
            "characters": state.get("active_characters", [])
        }
        semantic.ingest(payload, collection_name=collection_name)


    lexical_index_dir = os.environ.get("LEXICAL_INDEX_DIR")
    if db_path and os.path.exists(db_path) and lexical_index_dir:
        try:
            retriever = HybridRetriever(db_path=db_path)
            retriever.sync_lexical_index(collection_name)
            retriever.lexical.save(lexical_index_dir)
        except Exception as e:
            print(f"BM25 Sync error: {e}")


    path_to_state_store = os.environ.get("PATH_TO_STATE_STORE")
    if path_to_state_store:

        world_state = compute_state_at(timeline_pos)

        world_state.apply_diff(diff.model_dump())
        
        response_record = {
            "iteration": len(state.get("tool_history", [])),
            "timeline_position": timeline_pos,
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


    if wiki_root and os.path.exists(wiki_root):
        try:
            subprocess.run(["git", "add", "."], cwd=wiki_root, capture_output=True)
            subprocess.run(["git", "commit", "-m", f"Novellum Auto-Commit: Scene {timeline_pos}"], cwd=wiki_root, capture_output=True)
        except Exception:
            pass

    return {"final_output": draft}


def route_classifier(state: AgentState) -> str:
    return state.get("query_type", "qa_query")

def route_reconciler(state: AgentState) -> str:

    conflicts = state.get("lore_conflicts", [])
    if any(c["severity"] == "CRITICAL" for c in conflicts):

        if state.get("iteration_count", 0) < 3:
            return "critic"
        else:
            return "user_intervention"
    return "commit"

def route_qa(state: AgentState) -> str:

    if state.get("messages") and hasattr(state["messages"][-1], "tool_calls") and state["messages"][-1].tool_calls:
        return "tools"
    return END


workflow = StateGraph(AgentState)


workflow.add_node("classifier", classifier)
workflow.add_node("qa_query", qa_query)
workflow.add_node("researcher", researcher)
workflow.add_node("writer", writer)
workflow.add_node("reconciler", reconciler)
workflow.add_node("critic", critic)
workflow.add_node("commit", commit_node)
workflow.add_node("tools", ToolNode(ALL_TOOLS))


workflow.add_edge(START, "classifier")

workflow.add_conditional_edges(
    "classifier",
    route_classifier,
    {
        "prose generation": "researcher",
        "qa query": "qa_query"
    }
)

workflow.add_conditional_edges(
    "qa_query",
    route_qa,
    {
        "tools": "tools",
        END: END
    }
)

workflow.add_edge("tools", "qa_query")

workflow.add_edge("researcher", "writer")
workflow.add_edge("writer", "reconciler")

workflow.add_conditional_edges(
    "reconciler",
    route_reconciler,
    {
        "critic": "critic",
        "user_intervention": END,
        "commit": "commit"
    }
)

workflow.add_edge("critic", "writer")
workflow.add_edge("commit", END)


graph = workflow.compile()
