from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field

from film_pipeline.agent.story_bible import StoryBible, merge_bible_update
from film_pipeline.prompting import effective_variant_id
from film_pipeline.settings import get_settings, repo_root


class SceneRecord(BaseModel):
    scene_id: str
    title: str = ""
    beat: str = ""
    duration_hint_s: Optional[float] = None
    scene_prompt: Optional[str] = None
    negative_prompt: Optional[str] = None
    output_path: Optional[str] = None
    status: str = "pending"
    attempt: int = 1
    last_error: Optional[str] = None
    evaluation: Optional[dict[str, Any]] = None
    decision: Optional[str] = None


class FilmProject(BaseModel):
    schema_version: int = 1
    project_id: str
    title: str
    concept: str = ""
    profile: str
    tier: str
    status: str = "draft"
    plan_approved: bool = False
    current_job_id: Optional[str] = None
    created_at: str
    updated_at: str
    story_bible: StoryBible = Field(default_factory=StoryBible)
    scenes: list[SceneRecord] = Field(default_factory=list)
    prompting_variant: Optional[str] = None
    condition: str = "agentic"

    def scene(self, scene_id: str) -> Optional[SceneRecord]:
        for s in self.scenes:
            if s.scene_id == scene_id:
                return s
        return None


def _projects_root() -> Path:
    settings = get_settings()
    root = Path(settings.film_projects_dir)
    if not root.is_absolute():
        root = repo_root() / root
    root.mkdir(parents=True, exist_ok=True)
    return root


def _project_dir(project_id: str) -> Path:
    if (
        not project_id
        or project_id in {".", ".."}
        or "/" in project_id
        or "\\" in project_id
        or ".." in project_id
    ):
        raise FileNotFoundError(f"Unknown project: {project_id}")
    return _projects_root() / project_id


def _atomic_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_project(
    *,
    title: str,
    concept: str,
    profile: str,
    tier: str,
    condition: Optional[str] = None,
    prompting_variant: Optional[str] = None,
) -> FilmProject:
    project_id = str(uuid.uuid4())
    now = _now_iso()
    project = FilmProject(
        project_id=project_id,
        title=title.strip() or "Untitled film",
        concept=concept.strip(),
        profile=profile,
        tier=tier,
        created_at=now,
        updated_at=now,
        condition=condition or "agentic",
        prompting_variant=effective_variant_id(prompting_variant),
    )
    save_project(project)
    return project


def save_project(project: FilmProject) -> None:
    project.updated_at = _now_iso()
    path = _project_dir(project.project_id) / "project.json"
    _atomic_write(path, project.model_dump())


def load_project(project_id: str) -> FilmProject:
    path = _project_dir(project_id) / "project.json"
    if not path.is_file():
        raise FileNotFoundError(f"Unknown film project: {project_id}")
    data = json.loads(path.read_text(encoding="utf-8"))
    return FilmProject.model_validate(data)


def list_projects() -> list[dict[str, Any]]:
    root = _projects_root()
    summaries: list[dict[str, Any]] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        path = child / "project.json"
        if not path.is_file():
            continue
        try:
            p = FilmProject.model_validate(json.loads(path.read_text(encoding="utf-8")))
        except Exception:
            continue
        summaries.append(
            {
                "project_id": p.project_id,
                "title": p.title,
                "status": p.status,
                "plan_approved": p.plan_approved,
                "scene_count": len(p.scenes),
                "updated_at": p.updated_at,
            }
        )
    summaries.sort(key=lambda s: s.get("updated_at") or "", reverse=True)
    return summaries


def load_story_bible(project_id: str) -> StoryBible:
    return load_project(project_id).story_bible


def save_story_bible(project_id: str, patch: dict[str, Any]) -> StoryBible:
    project = load_project(project_id)
    project.story_bible = merge_bible_update(project.story_bible, patch)
    save_project(project)
    return project.story_bible


def story_bible_path(project_id: str) -> Path:
    """Optional on-disk bible mirror (project.json is canonical)."""
    return _project_dir(project_id) / "story_bible.json"


def mirror_story_bible_file(project: FilmProject) -> None:
    path = story_bible_path(project.project_id)
    _atomic_write(path, project.story_bible.model_dump())
