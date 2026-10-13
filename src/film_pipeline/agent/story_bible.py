from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class CharacterEntry(BaseModel):
    name: str = ""
    description: str = ""


class StoryBible(BaseModel):
    schema_version: int = 1
    logline: str = ""
    tone: str = ""
    visual_style: str = ""
    characters: list[CharacterEntry] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)

    def to_context_block(self) -> str:
        lines = []
        if self.logline:
            lines.append(f"Logline: {self.logline}")
        if self.tone:
            lines.append(f"Tone: {self.tone}")
        if self.visual_style:
            lines.append(f"Visual style: {self.visual_style}")
        for c in self.characters:
            if c.name or c.description:
                lines.append(f"Character {c.name}: {c.description}")
        for item in self.constraints:
            lines.append(f"Constraint: {item}")
        return "\n".join(lines) or "(no story bible yet)"


def merge_bible_update(current: StoryBible, patch: dict[str, Any]) -> StoryBible:
    data = current.model_dump()
    for key, val in patch.items():
        if key == "characters" and isinstance(val, list):
            data["characters"] = val
        elif key in data and val is not None:
            data[key] = val
    return StoryBible.model_validate(data)
