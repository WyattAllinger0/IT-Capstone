from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from film_pipeline import prompting, reporting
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


