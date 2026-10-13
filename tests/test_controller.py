from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from film_pipeline.agent.controller import FilmController
from film_pipeline.agent.session_store import SceneRecord
from workbench.app import app


@pytest.fixture
def controller(repo_tmp) -> FilmController:
    return FilmController()


def test_retry_increments_attempt_until_max(controller: FilmController, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FILM_SCENE_MAX_ATTEMPTS", "2")
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    project = controller.create_project(
        title="T",
        concept="A short test",
        profile="5070",
        tier="smoke",
    )
    project.scenes = [SceneRecord(scene_id="s01", title="One", status="evaluated", attempt=2)]
    project.plan_approved = True
    from film_pipeline.agent import session_store

    session_store.save_project(project)
    with pytest.raises(ValueError, match="Max attempts"):
        controller.apply_decision(project.project_id, "s01", "retry")
    get_settings.cache_clear()


def test_retry_resets_scene_for_regenerate(controller: FilmController, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FILM_SCENE_MAX_ATTEMPTS", "3")
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    project = controller.create_project(
        title="T",
        concept="A short test",
        profile="5070",
        tier="smoke",
    )
    project.scenes = [
        SceneRecord(
            scene_id="s01",
            title="One",
            status="evaluated",
            attempt=1,
            output_path="/tmp/clip.mp4",
            evaluation={"pass": False},
        )
    ]
    project.plan_approved = True
    from film_pipeline.agent import session_store

    session_store.save_project(project)
    updated = controller.apply_decision(project.project_id, "s01", "retry")
    scene = updated.scene("s01")
    assert scene is not None
    assert scene.attempt == 2
    assert scene.status == "pending"
    assert scene.output_path is None
    assert scene.evaluation is None
    get_settings.cache_clear()


def test_film_plan_endpoint_502_when_ollama_down(repo_tmp) -> None:
    client = TestClient(app)
    create = client.post(
        "/api/film/projects",
        json={"title": "Cap", "concept": "Ocean sunset", "profile": "5070", "tier": "smoke"},
    )
    assert create.status_code == 200
    project_id = create.json()["project"]["project_id"]
    with patch("film_pipeline.agent.workflow.ollama_client.ping", return_value=False):
        resp = client.post(f"/api/film/projects/{project_id}/plan")
    assert resp.status_code == 502
    assert "ollama" in resp.json()["detail"].lower()


def test_film_evaluate_missing_clip_is_actionable(repo_tmp) -> None:
    client = TestClient(app)
    create = client.post(
        "/api/film/projects",
        json={"title": "Cap", "concept": "Test", "profile": "5070", "tier": "smoke"},
    )
    project_id = create.json()["project"]["project_id"]
    from film_pipeline.agent import session_store

    project = session_store.load_project(project_id)
    project.plan_approved = True
    project.scenes = [SceneRecord(scene_id="s01", title="One")]
    session_store.save_project(project)
    with patch("film_pipeline.agent.workflow.ollama_client.ping", return_value=True):
        resp = client.post(f"/api/film/projects/{project_id}/scenes/s01/evaluate")
    assert resp.status_code == 400
    assert "clip" in resp.json()["detail"].lower() or "generate" in resp.json()["detail"].lower()


def test_generate_failure_persists_last_error(controller: FilmController) -> None:
    project = controller.create_project(
        title="T",
        concept="Test",
        profile="5070",
        tier="smoke",
    )
    project.plan_approved = True
    project.scenes = [SceneRecord(scene_id="s01", title="One")]
    from film_pipeline.agent import session_store

    session_store.save_project(project)
    with patch("film_pipeline.agent.workflow.comfy_client.ping", return_value=True):
        with patch(
            "film_pipeline.agent.workflow.ollama_client.plan_scene_prompt",
            return_value={"scene_prompt": "test prompt", "negative_prompt": ""},
        ):
            with patch(
                "film_pipeline.agent.workflow.comfy_client.generate_smoke",
                side_effect=RuntimeError("Comfy blew up"),
            ):
                with pytest.raises(RuntimeError):
                    controller.generate_scene(project.project_id, "s01")
    reloaded = session_store.load_project(project.project_id)
    scene = reloaded.scene("s01")
    assert scene is not None
    assert scene.status == "failed"
    assert "Comfy blew up" in (scene.last_error or "")


def test_film_plan_mocked_persists_scenes(controller: FilmController) -> None:
    project = controller.create_project(
        title="T",
        concept="Robot learns to dance",
        profile="5070",
        tier="smoke",
    )
    plan_json = {
        "logline": "A robot dances",
        "tone": "playful",
        "visual_style": "neon",
        "characters": [],
        "constraints": [],
        "scenes": [{"scene_id": "s01", "title": "Intro", "beat": "Robot wakes up"}],
    }
    with patch("film_pipeline.agent.workflow.ollama_client.ping", return_value=True):
        with patch("film_pipeline.agent.workflow.run_planner_session", return_value=plan_json):
            updated = controller.plan(project.project_id)
    assert updated.status == "plan_pending"
    assert len(updated.scenes) == 1
    assert updated.scenes[0].scene_id == "s01"
