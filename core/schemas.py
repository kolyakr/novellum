from typing import Any, Dict, List, Literal, Optional, Set, Tuple, TypedDict
from pydantic import BaseModel, Field

class PropertyUpdate(BaseModel):
    entity: str = Field(description="Canonical name of the entity being updated.")
    attribute: Literal["status", "occupation", "health"] = Field(
        description="The attribute being updated. Must be status, occupation, or health."
    )
    value: str = Field(description="The new value for the attribute.")

class RelationshipUpdate(BaseModel):
    subject: str = Field(description="Canonical name of the subject entity.")
    predicate: Literal["LOCATED_IN", "POSSESSES", "ALLIED_WITH"] = Field(
        description="The relationship predicate. Must be LOCATED_IN, POSSESSES, or ALLIED_WITH."
    )
    target: str = Field(description="Canonical name of the target entity.")
    operation: Literal["add", "remove"] = Field(
        description="Whether to add or remove this relationship."
    )

class WorldStateDiff(BaseModel):
    events: List[str] = Field(
        default_factory=list,
        description="Concise active-voice descriptions of narrative events."
    )
    property_updates: List[PropertyUpdate] = Field(
        default_factory=list,
        description="List of updates to entity properties."
    )
    relationship_updates: List[RelationshipUpdate] = Field(
        default_factory=list,
        description="List of updates to relationships."
    )

class Conflict(TypedDict):
    conflict_type: str
    description: str
    severity: str

class AgentState(TypedDict):

    messages: List[Any]
    

    active_chapter: int
    timeline_position: float
    user_prompt: str
    narrative_draft: str
    

    query_type: Literal["prose generation", "qa query"]
    

    tool_history: List[Dict[str, Any]]
    working_memory: str
    

    retrieved_lore: List[Dict[str, Any]]
    retrieved_scenes: List[Dict[str, Any]]
    

    tension_score: float
    active_characters: List[str]
    

    lore_conflicts: List[Conflict]
    iteration_count: int
    

    final_output: str
