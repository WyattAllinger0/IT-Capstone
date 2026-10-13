from __future__ import annotations

from typing import Any, Literal

from film_pipeline.agent import session_store
from film_pipeline.agent.session_store import FilmProject
from film_pipeline.agent.story_bible import merge_bible_update
from film_pipeline.agent.workflow import (
    run_plan,
    run_quick_plan_and_clip,
    run_scene_evaluate,
    run_scene_generate,
)
from film_pipeline.settings import get_settings

Decision = Literal["accept", "retry", "flag"]

__all__ = ["FilmController", "Decision"]


class FilmController:
    def create_project(
        self,
        *,
        title: str,
        concept: str,
        profile: str,
        tier: str,
        condition: str | None = None,
        prompting_variant: str | None = None,
    ) -> FilmProject:
        return session_store.create_project(
            title=title,
            concept=concept,
            profile=profile,
            tier=tier,
            condition=condition,
            prompting_variant=prompting_variant,
        )

    def get_project(self, project_id: str) -> FilmProject:
        return session_store.load_project(project_id)

    def list_projects(self) -> list[dict[str, Any]]:
        return session_store.list_projects()

    def plan(self, project_id: str) -> FilmProject:
        project = session_store.load_project(project_id)
        try:
            project = run_plan(project)
        finally:
            session_store.save_project(project)
        return project

    def approve_plan(self, project_id: str) -> FilmProject:
        project = session_store.load_project(project_id)
        if project.status != "plan_pending" or not project.scenes:
            raise ValueError("Nothing to approve; run plan first.")
        project.plan_approved = True
        project.status = "approved"
        session_store.save_project(project)
        return project

    def generate_scene(self, project_id: str, scene_id: str) -> FilmProject:
        project = session_store.load_project(project_id)
        try:
            project = run_scene_generate(project, scene_id)
        finally:
            session_store.save_project(project)
        return project

    def evaluate_scene(self, project_id: str, scene_id: str) -> FilmProject:
        project = session_store.load_project(project_id)
        try:
            project = run_scene_evaluate(project, scene_id)
        finally:
            session_store.save_project(project)
        return project

    def apply_decision(self, project_id: str, scene_id: str, decision: Decision) -> FilmProject:
        settings = get_settings()
        max_attempts = settings.film_scene_max_attempts
        project = session_store.load_project(project_id)
        scene = project.scene(scene_id)
        if not scene:
            raise ValueError(f"Unknown scene: {scene_id}")

        if decision == "accept":
            scene.decision = "accept"
            scene.status = "accepted"
        elif decision == "flag":
            scene.decision = "flag"
            scene.status = "flagged"
        elif decision == "retry":
            if scene.attempt >= max_attempts:
                raise ValueError(
                    f"Max attempts ({max_attempts}) reached for {scene_id}; accept or flag instead."
                )
            scene.attempt += 1
            scene.decision = "retry"
            scene.status = "pending"
            scene.output_path = None
            scene.evaluation = None
            scene.last_error = None
        else:
            raise ValueError(f"Unknown decision: {decision!r}")

        session_store.save_project(project)
        return project

    def update_story_bible(self, project_id: str, patch: dict[str, Any]) -> FilmProject:
        project = session_store.load_project(project_id)
        project.story_bible = merge_bible_update(project.story_bible, patch)
        session_store.mirror_story_bible_file(project)
        session_store.save_project(project)
        return project

    def run_quick_agent(self, **kwargs: Any) -> dict[str, Any]:
        return run_quick_plan_and_clip(**kwargs)
