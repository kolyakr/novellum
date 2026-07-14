import re
import yaml
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

AUTHOR_START_TAG = "<!-- author-write-start -->"
AUTHOR_END_TAG = "<!-- author-write-end -->"
AI_START_TAG = "<!-- ai-sync-start -->"
AI_END_TAG = "<!-- ai-sync-end -->"

def extract_zones(content: str) -> Dict[str, Optional[str]]:
    """
    Extracts content inside <!-- author-write-start --> and <!-- ai-sync-start --> zones.
    """
    author_regex = re.compile(
        rf"{re.escape(AUTHOR_START_TAG)}(.*?){re.escape(AUTHOR_END_TAG)}",
        re.DOTALL | re.IGNORECASE
    )
    ai_regex = re.compile(
        rf"{re.escape(AI_START_TAG)}(.*?){re.escape(AI_END_TAG)}",
        re.DOTALL | re.IGNORECASE
    )

    author_match = author_regex.search(content)
    ai_match = ai_regex.search(content)

    return {
        "author_notes": author_match.group(1).strip() if author_match else None,
        "ai_lore": ai_match.group(1).strip() if ai_match else None
    }

def parse_markdown_file(file_path: Union[str, Path]) -> Tuple[Dict[str, Any], Dict[str, Optional[str]], List[str], str]:
    """
    Parses a markdown sheet and returns (metadata, zones, chronology_events, description).
    """
    path = Path(file_path)
    if not path.exists():
        return {}, {"author_notes": None, "ai_lore": None}, [], ""

    with open(path, "r", encoding="utf-8") as f:
        content = f.read()


    metadata = {}
    remaining = content
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) >= 3:
            try:
                metadata = yaml.safe_load(parts[1]) or {}
                remaining = parts[2]
            except Exception:
                pass


    zones = extract_zones(content)


    description_lines = []
    chronology_events = []
    in_chronology = False

    for line in remaining.splitlines():

        if line.strip().startswith("## Chronology"):
            in_chronology = True
            continue
        elif in_chronology:
            if line.strip().startswith("-"):
                chronology_events.append(line.strip())
            continue
        

        if not any(header in line for header in ["# ", "## Author Notes", "## AI Extracted Lore", AUTHOR_START_TAG, AUTHOR_END_TAG, AI_START_TAG, AI_END_TAG]):
            if line.strip():
                description_lines.append(line.strip())

    description = "\n".join(description_lines).strip()
    return metadata, zones, chronology_events, description

def write_markdown_file(
    file_path: Union[str, Path],
    metadata: Dict[str, Any],
    author_notes: str,
    ai_lore: str,
    chronology: List[str],
    title: str,
    description: str = ""
) -> bool:
    """
    Constructs and writes the entity sheet to disk.
    """
    path = Path(file_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    yaml_str = yaml.dump(metadata, default_flow_style=False, sort_keys=False).strip()

    lines = [
        "---",
        yaml_str,
        "---",
        "",
        f"# {title}",
        f"{description}\n" if description else "",
        "## Author Notes [PROTECTED]",
        AUTHOR_START_TAG,
        author_notes.strip() if author_notes else "",
        AUTHOR_END_TAG,
        "",
        "## AI Extracted Lore",
        AI_START_TAG,
        ai_lore.strip() if ai_lore else "",
        AI_END_TAG,
        "",
        "## Chronology"
    ]
    
    for event in chronology:
        lines.append(event)
    
    lines.append("")

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return True

def write_ai_zones(file_path: Union[str, Path], new_ai_lore: str) -> bool:
    """
    Replaces content strictly within the AI sync tags in an existing file.
    """
    path = Path(file_path)
    if not path.exists():
        return False

    with open(path, "r", encoding="utf-8") as f:
        content = f.read()

    ai_regex = re.compile(
        rf"({re.escape(AI_START_TAG)}).*?({re.escape(AI_END_TAG)})",
        re.DOTALL | re.IGNORECASE
    )

    replacement = f"\\1\n{new_ai_lore.strip()}\n\\2"
    new_content, count = ai_regex.subn(replacement, content)

    if count > 0:
        with open(path, "w", encoding="utf-8") as f:
            f.write(new_content)
        return True
    return False

def write_author_zone(file_path: Union[str, Path], new_author_notes: str) -> bool:
    """
    Replaces content strictly within the Author protected tags in an existing file.
    """
    path = Path(file_path)
    if not path.exists():
        return False

    with open(path, "r", encoding="utf-8") as f:
        content = f.read()

    author_regex = re.compile(
        rf"({re.escape(AUTHOR_START_TAG)}).*?({re.escape(AUTHOR_END_TAG)})",
        re.DOTALL | re.IGNORECASE
    )

    replacement = f"\\1\n{new_author_notes.strip()}\n\\2"
    new_content, count = author_regex.subn(replacement, content)

    if count > 0:
        with open(path, "w", encoding="utf-8") as f:
            f.write(new_content)
        return True
    return False

def append_chronology_event(file_path: Union[str, Path], timeline_pos: float, event: str) -> bool:
    """
    Appends a chronological event to the entity file.
    """
    path = Path(file_path)
    if not path.exists():
        return False

    metadata, zones, chronology, description = parse_markdown_file(path)
    new_event = f"- **Timeline {timeline_pos}**: {event}"
    

    if new_event not in chronology:
        chronology.append(new_event)

    title = metadata.get("name", path.stem.replace("_", " "))
    return write_markdown_file(
        file_path=path,
        metadata=metadata,
        author_notes=zones["author_notes"] or "",
        ai_lore=zones["ai_lore"] or "",
        chronology=chronology,
        title=title,
        description=description
    )
