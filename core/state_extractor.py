import os
from typing import Any, Dict, List, Optional, Set, Tuple, Union
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from core.schemas import WorldStateDiff

load_dotenv()

SYSTEM_PROMPT = """
You are the State Reconciler Agent. Your task is to read the provided TARGET PROSE and extract all changes to the world state (events, property updates, and relationship updates) matching the structured schema.

You are provided with:
1. ACTIVE WORLD CONTEXT: A running list of known entities and their aliases.
2. CURRENT WORLD STATE: A list of active relationships (who is where, who has what) to help you track what needs to be removed or overwritten.
3. PREVIOUS NARRATIVE CONTEXT: The immediately preceding text to help you resolve pronouns (he, she, they) or to have better context of what's going on.
4. TARGET PROSE TO PROCESS: The active text slice from which you must extract updates.

---

### COGNITIVE RESOLUTION RULES:
1. **RESOLVE PRONOUNS**: Use the PREVIOUS NARRATIVE CONTEXT to determine who pronouns or roles in the TARGET PROSE refer to.
2. **ALIGN NAMES**: Map all resolved entities to their canonical names in the ACTIVE WORLD CONTEXT. Do not create duplicate entities.
3. **STAGE NEW ENTITIES**: If a new character, item, or location is introduced in the TARGET PROSE that is NOT in the ACTIVE WORLD CONTEXT, explicitly state that you are creating a new entity. Verify it is not a duplicate under another name by checking the PREVIOUS NARRATIVE CONTEXT.
4. **NET-CHANGE EXTRACTION ONLY**: Only extract updates that explicitly alter the state by the END of the TARGET PROSE. Compress all intermediate steps into the final resulting state.
5. **SEMANTIC MAPPING**: Interpret complex human events into the strict allowed schema. For example, use `ALLIED_WITH` for marriages, friendships, or loyalties. Use property `status: dead` for deaths.

---

### OUTPUT FORMAT:
You must structure your response to output the final resulting state changes matching the schema constraints exactly.
Allowed predicates: `LOCATED_IN`, `POSSESSES`, `ALLIED_WITH`.
Allowed property attributes: `status`, `occupation`, `health`.
"""

def build_reconciler_prompt(
    characters: List[str],
    locations: List[str],
    items: List[str],
    active_relationships: Union[List[Tuple[str, str, str]], Set[Tuple[str, str, str]]],
    previous_context: str,
    target_prose: str
) -> str:
    """
    Constructs the input message template for the State Reconciler Agent.
    """
    char_str = "\n".join([f"- {c}" for c in characters]) if characters else "None"
    loc_str = "\n".join([f"- {l}" for l in locations]) if locations else "None"
    item_str = "\n".join([f"- {i}" for i in items]) if items else "None"
    
    if active_relationships:
        rel_str = "\n".join(sorted([f"- {s} is {p} {t}" for s, p, t in active_relationships]))
    else:
        rel_str = "None"
        
    prompt = f"""
### ACTIVE WORLD CONTEXT (Known entities & aliases):
Characters:
{char_str}

Locations:
{loc_str}

Items:
{item_str}

### CURRENT WORLD STATE (Active Relationships):
{rel_str}

---

### PREVIOUS NARRATIVE CONTEXT (Read-Only context for pronouns):
{previous_context or "No previous context available."}

### TARGET PROSE TO PROCESS (Extract from this text):
{target_prose}
"""
    return prompt.strip()

def extract_state_diff(
    draft_text: str,
    characters: List[str],
    locations: List[str],
    items: List[str],
    active_relationships: Union[List[Tuple[str, str, str]], Set[Tuple[str, str, str]]],
    previous_context: str,
    model_name: str = "openai/gpt-oss-120b",
    api_key: Optional[str] = None
) -> WorldStateDiff:
    """
    Calls Llama 3 via Groq to extract structured world-state changes.
    """
    key = api_key or os.environ.get("GROQ_API_KEY")
    if not key:
        raise ValueError("GROQ_API_KEY environment variable is not set.")

    llm = ChatGroq(
        model=model_name,
        temperature=0.0,
        api_key=key
    )
    
    structured_llm = llm.with_structured_output(WorldStateDiff)
    
    user_prompt = build_reconciler_prompt(
        characters=characters,
        locations=locations,
        items=items,
        active_relationships=active_relationships,
        previous_context=previous_context,
        target_prose=draft_text
    )
    
    response = structured_llm.invoke([
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt}
    ])
    
    return response
