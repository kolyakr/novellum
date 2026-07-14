import os
import tempfile
from pathlib import Path
import pytest
from core.schemas import PropertyUpdate, RelationshipUpdate, WorldStateDiff
from core.obsidian_sync import (
    extract_zones,
    write_ai_zones,
    write_author_zone,
    parse_markdown_file,
    write_markdown_file
)
from core.agents import MockWorldState
from core.agents import check_travel_feasibility, check_exclusive_locations

def test_pydantic_schemas():
    """
    Verifies that property updates, relationship updates, and diff structures serialize properly.
    """
    prop = PropertyUpdate(entity="Marcus", attribute="status", value="injured")
    assert prop.entity == "Marcus"
    assert prop.attribute == "status"
    assert prop.value == "injured"

    rel = RelationshipUpdate(
        subject="Marcus",
        predicate="LOCATED_IN",
        target="Geneva",
        operation="add"
    )
    assert rel.subject == "Marcus"
    assert rel.predicate == "LOCATED_IN"
    assert rel.target == "Geneva"
    assert rel.operation == "add"

    diff = WorldStateDiff(
        events=["Marcus traveled to Geneva."],
        property_updates=[prop],
        relationship_updates=[rel]
    )
    assert len(diff.events) == 1
    assert len(diff.property_updates) == 1
    assert len(diff.relationship_updates) == 1

def test_obsidian_zone_splicing():
    """
    Tests markdown zone extraction and zone-splicing edits.
    """
    raw_markdown = """---
name: Victor Frankenstein
status: alive
---

# Victor Frankenstein

## Author Notes [PROTECTED]
<!-- author-write-start -->
Victor wants to find secret keys.
<!-- author-write-end -->

## AI Extracted Lore
<!-- ai-sync-start -->
- Allied with: Elizabeth
<!-- ai-sync-end -->

## Chronology
- **Timeline 1.0**: Initial entry.
"""

    zones = extract_zones(raw_markdown)
    assert zones["author_notes"] == "Victor wants to find secret keys."
    assert zones["ai_lore"] == "- Allied with: Elizabeth"

    with tempfile.TemporaryDirectory() as tmpdir:
        file_path = Path(tmpdir) / "Victor_Frankenstein.md"

        write_markdown_file(
            file_path=file_path,
            metadata={"name": "Victor Frankenstein", "status": "alive"},
            author_notes="Author notes here.",
            ai_lore="AI lore here.",
            chronology=["- **Timeline 1.0**: Initial entry."],
            title="Victor Frankenstein",
            description="Victor's profile."
        )

        assert file_path.exists()
        

        meta, read_zones, chronology, desc = parse_markdown_file(file_path)
        assert meta["name"] == "Victor Frankenstein"
        assert read_zones["author_notes"] == "Author notes here."
        assert read_zones["ai_lore"] == "AI lore here."
        assert chronology == ["- **Timeline 1.0**: Initial entry."]


        success_ai = write_ai_zones(file_path, "New AI updates.")
        assert success_ai
        _, updated_zones, _, _ = parse_markdown_file(file_path)
        assert updated_zones["ai_lore"] == "New AI updates."
        assert updated_zones["author_notes"] == "Author notes here."


        success_auth = write_author_zone(file_path, "New author comments.")
        assert success_auth
        _, final_zones, _, _ = parse_markdown_file(file_path)
        assert final_zones["author_notes"] == "New author comments."
        assert final_zones["ai_lore"] == "New AI updates."

def test_mock_world_state():
    """
    Verifies that the MockWorldState state machine transitions relationships and properties correctly.
    """
    state = MockWorldState()
    

    diff_1 = {
        "property_updates": [
            {"entity": "Victor", "attribute": "occupation", "value": "student"}
        ],
        "relationship_updates": [
            {"subject": "Victor", "predicate": "LOCATED_IN", "target": "Geneva", "operation": "add"},
            {"subject": "Victor", "predicate": "POSSESSES", "target": "Agrippa Volume", "operation": "add"}
        ]
    }
    state.apply_diff(diff_1)
    
    assert "Victor" in state.characters
    assert "Geneva" in state.locations
    assert "Agrippa Volume" in state.items
    assert state.properties["Victor"]["occupation"] == "student"
    assert ("Victor", "LOCATED_IN", "Geneva") in state.active_relationships
    assert ("Victor", "POSSESSES", "Agrippa Volume") in state.active_relationships


    diff_2 = {
        "relationship_updates": [
            {"subject": "Victor", "predicate": "LOCATED_IN", "target": "Ingolstadt", "operation": "add"}
        ]
    }
    state.apply_diff(diff_2)
    
    assert ("Victor", "LOCATED_IN", "Ingolstadt") in state.active_relationships

    assert ("Victor", "LOCATED_IN", "Geneva") not in state.active_relationships

def test_travel_feasibility_tool():
    """
    Tests travel feasibility calculation.
    """


    res_fail = check_travel_feasibility.invoke({
        "origin": "Geneva",
        "destination": "Ingolstadt",
        "travel_time_hours": 10.0,
        "method": "carriage"
    })
    assert "FAIL" in res_fail


    res_pass = check_travel_feasibility.invoke({
        "origin": "Geneva",
        "destination": "Ingolstadt",
        "travel_time_hours": 50.0,
        "method": "carriage"
    })
    assert "PASS" in res_pass
