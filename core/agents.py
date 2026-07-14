import os
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Set, Tuple, Union
from dotenv import load_dotenv

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_groq import ChatGroq

from core.schemas import AgentState, Conflict, WorldStateDiff
from core.state_extractor import extract_state_diff
from core.retrieval.fusion import HybridRetriever
import qdrant_client
from qdrant_client import models

load_dotenv()


class MockWorldState:
    def __init__(self):
        self.characters = set()
        self.locations = set()
        self.items = set()
        self.properties = {}
        self.active_relationships = set()

    def apply_diff(self, diff: Dict[str, Any]):
        if not diff:
            return
        

        for update in diff.get("relationship_updates", []):
            subj = update.get("subject")
            pred = update.get("predicate")
            tgt = update.get("target")
            op = update.get("operation", "add")
            
            if not subj or not pred or not tgt:
                continue
            

            if pred == "LOCATED_IN":
                self.locations.add(tgt)
            elif pred == "POSSESSES":
                self.items.add(tgt)
            else:
                self.characters.add(tgt)
            self.characters.add(subj)
            
            edge = (subj, pred, tgt)
            if op == "add":

                if pred == "LOCATED_IN":

                    self.active_relationships = {
                        e for e in self.active_relationships
                        if not (e[0] == subj and e[1] == "LOCATED_IN")
                    }
                self.active_relationships.add(edge)
            elif op == "remove":
                self.active_relationships.discard(edge)


        for update in diff.get("property_updates", []):
            ent = update.get("entity")
            attr = update.get("attribute")
            val = update.get("value")
            if not ent or not attr or not val:
                continue
            self.properties.setdefault(ent, {})[attr] = val
            if ent not in self.locations and ent not in self.items:
                self.characters.add(ent)

def compute_state_at(timeline_position: float) -> MockWorldState:
    state = MockWorldState()
    path = os.environ.get("PATH_TO_STATE_STORE")
    if not path or not os.path.exists(path):
        return state
        
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            record = json.loads(line)
            if record.get("timeline_position", 0.0) > timeline_position:
                break
            diff = record.get("parsed_json")
            if diff:
                state.apply_diff(diff)
    return state


def format_state_for_llm(records: List[Dict[str, Any]]) -> str:
    if not records:
        return "No active world state records found in the log."

    if len(records) == 1:
        record = records[0]
        t_pos = record.get("timeline_position", "Unknown")
        state = record.get("current_state", {})

        output = [
            f"### CURRENT WORLD STATE (Timeline Position: {t_pos})",
            "",
        ]

        chars = [c for c in state.get("characters", []) if c]
        locs = [l for l in state.get("locations", []) if l]
        items = [i for i in state.get("items", []) if i]

        output.append("#### Active Entities:")
        output.append(f"- **Characters**: {', '.join(chars) if chars else 'None'}")
        output.append(f"- **Locations**: {', '.join(locs) if locs else 'None'}")
        output.append(f"- **Items**: {', '.join(items) if items else 'None'}")
        output.append("")

        relationships = state.get("active_relationships", [])
        output.append("#### Active Relationships:")
        if relationships:
            for rel in relationships:
                if len(rel) == 3 and all(rel):
                    output.append(f"- {rel[0]} is {rel[1]} {rel[2]}")
        else:
            output.append("- None")
        output.append("")

        events = record.get("parsed_json", {}).get("events", [])
        if events:
            output.append("#### Latest Events in this Block:")
            for event in events:
                output.append(f"- {event}")
            output.append("")

        property_updates = record.get("parsed_json", {}).get("property_updates", [])
        if property_updates:
            output.append("#### Active Property Updates in this Block:")
            for update in property_updates:
                ent = update.get("entity")
                attr = update.get("attribute")
                val = update.get("value")
                if ent and attr and val:
                    output.append(f"- {ent}'s {attr} updated to: '{val}'")
            output.append("")

        return "\n".join(output)

    output = ["### HISTORICAL STATE LOG", ""]
    for record in records:
        t_pos = record.get("timeline_position", "Unknown")
        events = record.get("parsed_json", {}).get("events", [])
        prop_updates = record.get("parsed_json", {}).get("property_updates", [])

        output.append(f"#### [Timeline Position: {t_pos}]")

        if events:
            output.append("Events:")
            for event in events:
                output.append(f"  - {event}")

        if prop_updates:
            output.append("Property Changes:")
            for update in prop_updates:
                ent = update.get("entity")
                attr = update.get("attribute")
                val = update.get("value")
                if ent and attr and val:
                    output.append(f"  - {ent}'s {attr} set to: '{val}'")

        if not events and not prop_updates:
            output.append("  - No state changes occurred.")

        output.append("")

    return "\n".join(output)

def format_retrieved_context(retrieved_docs: List[Dict[str, Any]]) -> str:
    formatted_passages = []
    for i, doc in enumerate(retrieved_docs, 1):
        chapter = doc.get("chapter", "Unknown")
        timeline = doc.get("timeline_position", "Unknown")
        text = doc.get("text", "").strip()
        passage = (
            f'<passage index="{i}" chapter="{chapter}" timeline="{timeline}">\n'
            f"{text}\n"
            f"</passage>"
        )
        formatted_passages.append(passage)
    return "<context>\n" + "\n\n".join(formatted_passages) + "\n</context>"



@tool
def get_state(
    timeline_position_start: Optional[float] = None,
    timeline_position_end: Optional[float] = None,
) -> str:
    """Retrieves records and states from the JSONL state log.
    If both timeline_position_start and timeline_position_end are None,
    it returns only the current/latest state of the world (the last line).
    Otherwise, it returns a list of all state changes and snapshots within
    the specified timeline range (inclusive).
    """
    path_to_state_store = os.environ.get("PATH_TO_STATE_STORE")
    if not path_to_state_store or not os.path.exists(path_to_state_store):
        return "No active world state records found in the log."

    with open(path_to_state_store, "r", encoding="utf-8") as f:
        lines = [json.loads(line) for line in f if line.strip()]

    if not lines:
        return "No active world state records found in the log."

    if timeline_position_start is None and timeline_position_end is None:
        return format_state_for_llm([lines[-1]])

    start_bound = timeline_position_start if timeline_position_start is not None else 0.0
    end_bound = timeline_position_end if timeline_position_end is not None else float("inf")

    filtered_records = []
    for record in lines:
        t_pos = record.get("timeline_position")
        if t_pos is not None and start_bound <= t_pos <= end_bound:
            filtered_records.append(record)

    return format_state_for_llm(filtered_records)

@tool
def read_wiki_sheet(entity_name: str) -> str:
    """Reads a markdown sheet for a given character, location, or item from the
    Obsidian Wiki.
    It automatically searches the 'characters', 'locations', and
    'items' subfolders for a matching filename.
    """
    wiki_root_dir = os.environ.get("WIKI_ROOT_DIR")
    if not wiki_root_dir or not os.path.exists(wiki_root_dir):
        return "Wiki directory not found."
        
    sanitized_name = entity_name.strip().replace(" ", "_").replace("'", "")
    subfolders = ["characters", "locations", "items"]
    found_path = None

    for folder in subfolders:
        potential_path = os.path.join(wiki_root_dir, folder, f"{sanitized_name}.md")
        if os.path.exists(potential_path):
            found_path = potential_path
            break

    all_available_sheets = []
    if not found_path:
        for folder in subfolders:
            folder_path = os.path.join(wiki_root_dir, folder)
            if os.path.exists(folder_path):
                for filename in os.listdir(folder_path):
                    if filename.endswith(".md"):
                        basename = filename[:-3]
                        all_available_sheets.append(f"{folder}/{basename}")
                        if basename.lower() == sanitized_name.lower():
                            found_path = os.path.join(folder_path, filename)
                            break
            if found_path:
                break

    if found_path:
        try:
            with open(found_path, "r", encoding="utf-8") as f:
                return f.read()
        except Exception as e:
            return f"Error reading wiki sheet for '{entity_name}': {str(e)}"

    suggestions = ", ".join(all_available_sheets[:15])
    if len(all_available_sheets) > 15:
        suggestions += "..."
    return (
        f"Entity sheet '{entity_name}' not found in wiki.\n"
        f"Available wiki sheets: {suggestions if suggestions else 'None'}"
    )

@tool
def retrieve_hybrid_context(
    query: str,
    timeline_limit: Optional[float] = None,
    limit: int = 5,
) -> str:
    """Retrieves chronologically gated story passages using hybrid (Qdrant vector
    + BM25 lexical) retrieval with Cross-Encoder reranking.
    Returns the results formatted inside structured XML tags.
    """
    db_path = os.environ.get("DB_PATH")
    collection_name = os.environ.get("COLLECTION_NAME", "frankenstein")
    lexical_index_dir = os.environ.get("LEXICAL_INDEX_DIR")

    if not db_path or not os.path.exists(db_path):
        return "<context>\n<!-- Database directory not found. -->\n</context>"

    retriever = HybridRetriever(db_path=db_path)
    if lexical_index_dir and os.path.exists(lexical_index_dir):
        retriever.load_lexical_index(lexical_index_dir)
    else:
        retriever.sync_lexical_index(collection_name)

    raw_results = retriever.retrieve(
        query=query,
        collection_name=collection_name,
        timeline_limit=timeline_limit,
        limit=limit,
    )

    formatted_docs = []
    for doc in raw_results:
        payload = doc.get("payload", doc)
        formatted_docs.append({
            "text": payload.get("text", ""),
            "timeline_position": payload.get("timeline_position", "unknown"),
            "chapter": payload.get("chapter", "unknown"),
        })

    return format_retrieved_context(formatted_docs)

@tool
def read_timeline_passages(
    timeline_position_start: float,
    timeline_position_end: Optional[float] = None,
    limit: int = 50,
) -> str:
    """Reads prose passages from the Qdrant vector store matching a timeline
    position range, or a single timeline position.
    Returns the matches formatted inside structured XML tags.
    """
    db_path = os.environ.get("DB_PATH")
    collection_name = os.environ.get("COLLECTION_NAME", "frankenstein")

    if not db_path or not os.path.exists(db_path):
        return "<context>\n<!-- Database directory not found. -->\n</context>"

    client = qdrant_client.QdrantClient(path=db_path)
    start_val = timeline_position_start
    end_val = timeline_position_end if timeline_position_end is not None else timeline_position_start

    scroll_filter = models.Filter(
        must=[
            models.FieldCondition(
                key="timeline_position",
                range=models.Range(gte=start_val, lte=end_val),
            )
        ]
    )

    try:
        points, _ = client.scroll(
            collection_name=collection_name,
            scroll_filter=scroll_filter,
            limit=limit,
            with_payload=True,
            with_vectors=False,
        )
    except Exception as e:
        return f"<error>Failed to query vector store: {str(e)}</error>"

    if not points:
        return "<context>\n<!-- No matching passages found in the specified timeline range. -->\n</context>"

    sorted_points = sorted(
        points,
        key=lambda p: (p.payload.get("timeline_position", 0.0) if p.payload else 0.0)
    )

    formatted_docs = []
    for point in sorted_points:
        payload = point.payload or {}
        formatted_docs.append({
            "text": payload.get("text", ""),
            "timeline_position": payload.get("timeline_position", "unknown"),
            "chapter": payload.get("chapter", "unknown"),
        })

    return format_retrieved_context(formatted_docs)

@tool
def list_wiki_sheets() -> str:
    """Returns a compact list of all existing entity markdown sheets inside the
    characters, locations, and items folders of the Obsidian Wiki.
    Use this tool to see what entity names are available in the vault.
    """
    wiki_root_dir = os.environ.get("WIKI_ROOT_DIR")
    if not wiki_root_dir or not os.path.exists(wiki_root_dir):
        return "Wiki root directory not found."

    subfolders = ["characters", "locations", "items"]
    output = ["### EXISTING WIKI VAULT SHEETS:"]
    found_any = False

    for folder in subfolders:
        folder_path = os.path.join(wiki_root_dir, folder)
        if os.path.exists(folder_path) and os.path.isdir(folder_path):
            files = [
                filename[:-3]
                for filename in os.listdir(folder_path)
                if filename.endswith(".md")
            ]
            if files:
                found_any = True
                sorted_files = sorted(files)
                output.append(f"- **{folder}/**: {', '.join(sorted_files)}")
            else:
                output.append(f"- **{folder}/**: (empty)")
        else:
            output.append(f"- **{folder}/**: (directory missing)")

    if not found_any:
        return (
            "### EXISTING WIKI VAULT SHEETS:\n"
            "(No entity markdown sheets found in characters, locations, or items directories.)"
        )

    return "\n".join(output)

@tool
def check_travel_feasibility(origin: str, destination: str, travel_time_hours: float, method: str) -> str:
    """Checks if a character could realistically travel from origin to destination in travel_time_hours using method."""
    distances = {
        ("Geneva", "Ingolstadt"): 300,
        ("Geneva", "Naples"): 650,
        ("Geneva", "Lucerne"): 150,
        ("Geneva", "Lake Como"): 180,
        ("Geneva", "Country Home"): 10,
        ("Geneva", "Eastern Shore Country Place"): 15,
        ("Country Home", "Eastern Shore Country Place"): 8,
        ("Lake Como", "Geneva"): 180,
        ("Naples", "Lake Como"): 500,
    }
    
    orig = origin.strip()
    dest = destination.strip()
    

    found_dist = None
    for (o, d), val in distances.items():
        if (o.lower() == orig.lower() and d.lower() == dest.lower()) or (d.lower() == orig.lower() and o.lower() == dest.lower()):
            found_dist = val
            break
            
    if found_dist is None:
        return f"PASS: Assuming local travel between {origin} and {destination} is feasible."
        
    dist = found_dist
            
    speed = 4.0
    if method.lower() in ["carriage", "horse"]:
        speed = 8.0
    elif method.lower() in ["ship", "boat"]:
        speed = 6.0
        
    required_hours = dist / speed
    if travel_time_hours >= required_hours:
        return f"PASS: Travel from {origin} to {destination} is feasible. Distance ~{dist} miles. Required time: ~{required_hours:.1f} hours. Provided: {travel_time_hours} hours."
    else:
        return f"FAIL: Travel from {origin} to {destination} is NOT feasible. Distance ~{dist} miles. Required time: ~{required_hours:.1f} hours. Provided: {travel_time_hours} hours."

@tool
def check_exclusive_locations(entity_name: str, proposed_location: str) -> str:
    """Verifies if an entity is already located in a different location, to prevent dual-presence."""
    state = compute_state_at(float("inf"))
    current_loc = None
    for sub, pred, obj in state.active_relationships:
        if sub.lower() == entity_name.lower() and pred == "LOCATED_IN":
            current_loc = obj
            break
    if current_loc and current_loc.lower() != proposed_location.lower():
        return f"WARNING: {entity_name} is currently located in {current_loc}, but proposed to move to {proposed_location}."
    return f"PASS: No location conflict for {entity_name}."

ALL_TOOLS = [
    get_state,
    read_wiki_sheet,
    retrieve_hybrid_context,
    read_timeline_passages,
    list_wiki_sheets,
    check_travel_feasibility,
    check_exclusive_locations
]


CLASSIFIER_SYSTEM_PROMPT = """
You are a classifier agent. Your sole purpose is to route user input to either the Prose Generator or the Lore/Fact Checker.

### CLASSIFICATION CATEGORIES:
1. "prose generation": Use for creative writing, drafting scenes, dialogue, narrative expansions, outlines, or creative polishing (e.g., "Rewrite this", "Write a scene where...").
2. "qa query": Use for factual questions, lore lookups, timeline checks, character status inquiries, or logical consistency queries (e.g., "Where is Jonathan?", "Is Lucy alive?").

### RULES:
* IF the input is an administrative request (e.g., "Fix grammar", "Summarize this"), classify as "prose generation".
* IF the input is a hybrid, prioritize "prose generation".
* IF you are unsure, default to "qa query".
* YOUR FINAL LINE MUST BE ONLY the classification string ("prose generation" or "qa query").
"""

def classifier(state: AgentState) -> Dict[str, Any]:
    llm = ChatGroq(model="qwen/qwen3.6-27b", temperature=0.0)
    user_msg = state["messages"][-1].content if state.get("messages") else state.get("user_prompt", "")
    
    response = llm.invoke([
        {"role": "system", "content": CLASSIFIER_SYSTEM_PROMPT},
        {"role": "user", "content": user_msg}
    ])
    
    res = response.content.lower()
    if "prose generation" in res:
        query_type = "prose generation"
    else:
        query_type = "qa query"
        
    return {"query_type": query_type}


QA_QUERY_SYSTEM_PROMPT = """
You are the Continuity & Lore Auditor Agent for the narrative. Your objective is to answer user queries with high factual precision by navigating an event-sourced database, a structured wiki vault, and a vectorized text corpus.

### DYNAMIC NARRATIVE CONTEXT
Use these sections to maintain awareness of the current state:
**EXISTING WIKI VAULT SHEETS (Canonical Names):**
{wiki_sheets_context}

**TOOL EXECUTION HISTORY:**
{tool_history}

**WORKING MEMORY (Summary of retrieved facts):**
{working_memory}

### DATA ECOSYSTEM (TOOLS)
Use your tools dynamically:
1. `read_wiki_sheet(entity_name)`: Get entity profile.
2. `get_state(...)`: Get world state.
3. `read_timeline_passages(...)`: Fetches exact prose snippets.
4. `retrieve_hybrid_context(...)`: Hybrid search.

### REASONING PROTOCOL
1. **GROUNDING (Always First):** Map user query to canonical names from wiki sheets.
2. **ANALYTICAL INVESTIGATION:** Consult working memory and history. Avoid duplicate tool calls.
3. **SYNTHESIS:** Answer factually. Mention timelines as milestones. If facts are missing, state: "I cannot find a record of this event in the story's history so far."
4. **STOPPING CONDITION (CRITICAL):** Once you can answer the user's query from working memory, answer IMMEDIATELY. Do not run extra tool calls.
"""

def qa_query(state: AgentState) -> Dict[str, Any]:
    llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0.0)
    llm_with_tools = llm.bind_tools(ALL_TOOLS)

    tool_history_str = str(state.get("tool_history", []))
    working_mem = state.get("working_memory", "No context retrieved yet.")
    
    wiki_sheets = list_wiki_sheets.invoke({})
    
    sys_prompt = QA_QUERY_SYSTEM_PROMPT.format(
        wiki_sheets_context=wiki_sheets,
        tool_history=tool_history_str,
        working_memory=working_mem
    )
    
    messages = [SystemMessage(content=sys_prompt)] + state["messages"]
    response = llm_with_tools.invoke(messages)
    
    return {"messages": [response]}


RESEARCHER_SYSTEM_PROMPT = """
You are a Narrative Context Engine. Your task is to transform a complex, event-sourced world state into a concise "Scene Brief" for a generative prose model.

### THINKING PROTOCOL
1. **ENTITY PRUNING**: Scan the raw state and identify ONLY the entities that share the location or are explicitly interacting with the POV character.
2. **RELATIONSHIP FILTERING**: Keep ONLY relationships where both the subject and object are present in the current scene.
3. **STATUS/INVENTORY VERIFICATION**: Discard geographically or narratively irrelevant items/status values.
4. **MOMENTUM SYNTHESIS**: Analyze the last 3 timeline entries to capture the emotional/physical trajectory.
5. **CONSISTENCY CHECK**: Verify all active character locations.

### FINAL OUTPUT FORMAT (PROSE-READY CONTEXT BUFFER)
Output the result in this exact schema:

### 1. SCENE CONTEXT (THE "NOW")
- **Active Location:** [Exact location]
- **Present Entities:** [Filtered entities]
- **Active Narrative Goal:** [The POV character's immediate objective]

### 2. LORE CONSTRAINTS (THE "MUST-KNOWS")
- **Critical Status Changes:** [Only impact-heavy status updates]
- **Active Relationships:** [Filtered relationships]
- **Active Possessions:** [Inventory of items currently present]

### 3. NARRATIVE MOMENTUM (THE "PREVIOUS PAGES")
- [A 4-5 sentence summary of the emotional/physical trajectory of the last 3 entries]
"""

def researcher(state: AgentState) -> Dict[str, Any]:
    llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0.0)
    

    curr_pos = state["timeline_position"]
    state_db = compute_state_at(curr_pos)
    

    path_to_state_store = os.environ.get("PATH_TO_STATE_STORE")
    lines = []
    if path_to_state_store and os.path.exists(path_to_state_store):
        with open(path_to_state_store, "r", encoding="utf-8") as f:
            lines = [json.loads(line) for line in f if line.strip()]
            
    recent_events = []
    for line in lines[-3:]:
        recent_events.extend(line.get("parsed_json", {}).get("events", []))
        
    recent_events_str = "\n".join([f"- {ev}" for ev in recent_events])
    

    current_state_str = get_state.invoke({})
    
    raw_context = f"""
### RECENT EVENTS:
{recent_events_str}

### CURRENT STATE SNAPSHOT:
{current_state_str}

### USER INSTRUCTION:
{state['user_prompt']}
"""
    response = llm.invoke([
        {"role": "system", "content": RESEARCHER_SYSTEM_PROMPT},
        {"role": "user", "content": raw_context}
    ])
    
    return {"working_memory": response.content}


WRITER_SYSTEM_PROMPT = """
You are the Writer Agent. Your task is to generate high-quality narrative prose based on the USER INSTRUCTION and the SCENE BRIEF.

### LONG-RUN NOVEL RULES (CRITICAL):
- We are writing a single serialized scene or episode of a long-run novel.
- Do NOT write, summarize, or resolve the whole story at once.
- Keep the narrative pacing slow, focusing on immediate step-by-step actions, dialog, and sensory details.
- Do not resolve the plot. Leave the scene open-ended or on a cliffhanger so the next chapter can continue naturally.

### GENERAL RULES:
- Creative, evocative, and matching tone and tension (Tension score: {tension_score}).
- Respecting all active lore constraints (character status, locations, inventory).
- Resolving the active character voices.
- Do NOT skip ahead or resolve the scene prematurely.
- Output ONLY the narrative prose. Do not include markdown codeblocks or meta-discussion.
"""

def writer(state: AgentState) -> Dict[str, Any]:
    llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0.5)
    
    prompt = f"""
### SCENE BRIEF:
{state['working_memory']}

### USER INSTRUCTION:
{state['user_prompt']}
"""
    sys_prompt = WRITER_SYSTEM_PROMPT.format(tension_score=state.get("tension_score", 0.5))
    
    response = llm.invoke([
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": prompt}
    ])
    
    return {"narrative_draft": response.content}


def reconciler(state: AgentState) -> Dict[str, Any]:
    draft = state["narrative_draft"]
    curr_pos = state["timeline_position"]
    

    world_state = compute_state_at(curr_pos)
    

    relationships = sorted(list(world_state.active_relationships))
    

    db_path = os.environ.get("DB_PATH")
    collection_name = os.environ.get("COLLECTION_NAME", "frankenstein")
    prev_context = ""
    if db_path and os.path.exists(db_path):
        try:
            client = qdrant_client.QdrantClient(path=db_path)
            points, _ = client.scroll(
                collection_name=collection_name,
                scroll_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="timeline_position",
                            range=models.Range(lt=curr_pos),
                        )
                    ]
                ),
                limit=3,
                with_payload=True,
            )
            points.sort(key=lambda p: p.payload.get("timeline_position", 0.0))
            prev_context = "\n\n".join([p.payload.get("text", "") for p in points])
        except Exception:
            pass
            

    try:
        extracted_diff: WorldStateDiff = extract_state_diff(
            draft_text=draft,
            characters=list(world_state.characters),
            locations=list(world_state.locations),
            items=list(world_state.items),
            active_relationships=relationships,
            previous_context=prev_context
        )
    except Exception as e:

        extracted_diff = WorldStateDiff(events=["Extraction failed due to API connection error."], property_updates=[], relationship_updates=[])
        print(f"Extraction error: {e}")


    conflicts: List[Conflict] = []
    


    located_in_updates = [r for r in extracted_diff.relationship_updates if r.predicate == "LOCATED_IN" and r.operation == "add"]
    for rel in located_in_updates:
        subj = rel.subject
        dest = rel.target

        origin = None
        for s, p, t in world_state.active_relationships:
            if s.lower() == subj.lower() and p == "LOCATED_IN":
                origin = t
                break
        

        if origin and origin.lower() != dest.lower():


            res = check_travel_feasibility.invoke({
                "origin": origin,
                "destination": dest,
                "travel_time_hours": 12.0,
                "method": "carriage"
            })
            if "FAIL" in res:
                conflicts.append({
                    "conflict_type": "GEOGRAPHY_ERROR",
                    "description": f"{subj} traveled from {origin} to {dest} instantly. Check feasibility: {res}",
                    "severity": "CRITICAL"
                })


    possesses_updates = [r for r in extracted_diff.relationship_updates if r.predicate == "POSSESSES" and r.operation == "add"]
    for rel in possesses_updates:
        item = rel.target
        new_owner = rel.subject

        current_owner = None
        for s, p, t in world_state.active_relationships:
            if t.lower() == item.lower() and p == "POSSESSES":
                current_owner = s
                break
        if current_owner and current_owner.lower() != new_owner.lower():

            conflicts.append({
                "conflict_type": "STATE_CONTRADICTION",
                "description": f"{new_owner} took possession of {item}, which was owned by {current_owner}.",
                "severity": "WARNING"
            })


    for update in extracted_diff.property_updates:
        if update.attribute == "status" and update.value == "dead":

            ent = update.entity
            curr_status = world_state.properties.get(ent, {}).get("status")
            if curr_status == "dead":
                conflicts.append({
                    "conflict_type": "TIMELINE_VIOLATION",
                    "description": f"{ent} is already dead, but text depicts updates for them.",
                    "severity": "CRITICAL"
                })


    return {
        "lore_conflicts": conflicts,
        "working_memory": json.dumps(extracted_diff.model_dump())
    }


CRITIC_SYSTEM_PROMPT = """
You are the Critic Agent. Your task is to analyze the narrative draft and formulate target rewrite guidelines to resolve the listed world-state consistency contradictions.

### CONFLICTS FOUND:
{conflicts}

### DRAFT:
{draft}

### INSTRUCTIONS:
Formulate precise instructions for the writer on how to adjust the scene.
Do not regenerate the prose itself. Write only the bullet-pointed guide for rewriting.
"""

def critic(state: AgentState) -> Dict[str, Any]:
    llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0.0)
    conflicts_str = "\n".join([f"- [{c['severity']}] {c['conflict_type']}: {c['description']}" for c in state["lore_conflicts"]])
    
    prompt = CRITIC_SYSTEM_PROMPT.format(conflicts=conflicts_str, draft=state["narrative_draft"])
    response = llm.invoke([
        {"role": "system", "content": prompt}
    ])
    

    it_count = state.get("iteration_count", 0) + 1
    

    new_prompt = f"{state['user_prompt']}\n\n[REWRITE GUIDELINES FROM CRITIC]:\n{response.content}"
    
    return {
        "user_prompt": new_prompt,
        "iteration_count": it_count,
        "lore_conflicts": []
    }
