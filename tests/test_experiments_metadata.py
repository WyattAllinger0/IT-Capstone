from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from film_pipeline import prompting, reporting
from film_pipeline.agent.session_store import SceneRecord
from workbench.app import app


def test_prompting_variants_config_has_five() -> None:
    cfg = prompting.load_prompting_variants()
    assert len(cfg["variants"]) == 5
    assert cfg["default_variant"] == "short"


def test_smoke_defaults_condition_direct() -> None:
    client = TestClient(app)
    with patch("workbench.app.comfy_client.generate_smoke", return_value={"ok": True}) as mock_gen:
        resp = client.post(
            "/api/generate/smoke",
            json={"profile": "5070", "tier": "smoke", "prompt": "waves"},
        )
    assert resp.status_code == 200
    assert mock_gen.call_args.kwargs["condition"] == "direct"


def test_agent_defaults_condition_agentic() -> None:
    client = TestClient(app)
    with patch("film_pipeline.agent.workflow.ollama_client.ping", return_value=True):
        with patch("film_pipeline.agent.workflow.comfy_client.ping", return_value=True):
            with patch("film_pipeline.ollama_client.plan_scene_prompt", return_value={"scene_prompt": "x"}):
                with patch("film_pipeline.comfy_client.generate_smoke", return_value={"ok": True}) as mock_gen:
                    resp = client.post(
                        "/api/generate/agent",
                        json={"profile": "5070", "tier": "smoke", "idea": "sunset"},
                    )
    assert resp.status_code == 200
    assert mock_gen.call_args.kwargs["condition"] == "agentic"


def test_human_effort_emits_event(repo_tmp) -> None:
    client = TestClient(app)
    captured: dict = {}

    def fake_emit(**kwargs):
        captured.update(kwargs)
        return {"event_id": "he-1", "stored": True}

    with patch("workbench.app.emit_human_effort", side_effect=fake_emit) as mock_emit:
        resp = client.post(
            "/api/human-effort",
            json={
                "scene_id": "capstone-s03",
                "effort_minutes": 12.5,
                "task": "rubric review",
                "condition": "direct",
            },
        )
    assert resp.status_code == 200
    mock_emit.assert_called_once()
    assert mock_emit.call_args.kwargs["scene_id"] == "capstone-s03"
    assert mock_emit.call_args.kwargs["effort_minutes"] == 12.5


def test_export_csv_includes_human_effort() -> None:
    events = [
        {
            "event_type": "human_effort",
            "event_id": "e1",
            "extra": {"scene_id": "s1", "effort_minutes": 5},
        }
    ]
    csv_body = reporting.export_report_csv(events)
    assert "human_effort" in csv_body
    assert "s1" in csv_body


def test_rubric_import_appends_rows(repo_tmp) -> None:
    client = TestClient(app)
    csv_text = (
        "recorded_at,scene_id,iteration,dimension,score,condition,host_profile,notes,event_id\n"
        "2026-01-01T00:00:00Z,scene-a,1,visual,4,direct,5070,,,\n"
    )
    resp = client.post("/api/rubric/import", json={"csv_text": csv_text})
    assert resp.status_code == 200
    assert resp.json()["appended"] == 1
    rows = reporting.read_rubric_rows()
    assert any(r.get("scene_id") == "scene-a" for r in rows)


def test_comparison_rejects_unknown_variant() -> None:
    client = TestClient(app)
    resp = client.post(
        "/api/comparison/run",
        json={
            "profile": "5070",
            "candidate_ids": ["wan22"],
            "prompting_variant": "not-a-real-variant",
        },
    )
    assert resp.status_code == 400


def test_film_create_applies_default_variant(repo_tmp) -> None:
    from film_pipeline.agent import session_store
    from film_pipeline.agent.controller import FilmController

    controller = FilmController()
    project = controller.create_project(
        title="T",
        concept="Test",
        profile="5070",
        tier="smoke",
    )
    assert project.prompting_variant == "short"
    reloaded = session_store.load_project(project.project_id)
    assert reloaded.prompting_variant == "short"


def test_film_generate_passes_prompting_variant(repo_tmp) -> None:
    from film_pipeline.agent import session_store
    from film_pipeline.agent.controller import FilmController

    controller = FilmController()
    project = controller.create_project(
        title="T",
        concept="Test",
        profile="5070",
        tier="smoke",
        prompting_variant="director_note",
    )
    project.plan_approved = True
    project.scenes = [SceneRecord(scene_id="s01", title="One")]
    session_store.save_project(project)
    with patch("film_pipeline.agent.workflow.comfy_client.ping", return_value=True):
        with patch(
            "film_pipeline.agent.workflow.ollama_client.plan_scene_prompt",
            return_value={"scene_prompt": "p", "negative_prompt": ""},
        ) as mock_plan:
            with patch(
                "film_pipeline.agent.workflow.comfy_client.generate_smoke",
                return_value={"output_path": "/tmp/x.mp4"},
            ) as mock_gen:
                controller.generate_scene(project.project_id, "s01")
    assert mock_plan.call_args.kwargs["prompting_variant"] == "director_note"
    assert mock_gen.call_args.kwargs["prompting_variant"] == "director_note"
