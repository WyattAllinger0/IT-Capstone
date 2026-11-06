from __future__ import annotations

from unittest.mock import patch

import pytest

from film_pipeline import comparison


def test_expand_prompt_runs_seeds() -> None:
    prompts = [{"id": "a", "text": "hello", "seeds": None}]
    expanded = comparison._expand_prompt_runs(prompts, iterations=3, base_seed=101)
    assert len(expanded) == 3
    assert [p["seed"] for p in expanded] == [101, 102, 103]


def test_run_custom_queue_batch(monkeypatch) -> None:
    calls: list[dict] = []

    def fake_generate(**kwargs):
        calls.append(kwargs)
        return {"wall_seconds": 1.0, "output_path": "/tmp/x.mp4", "event_id": "ev1"}

    monkeypatch.setattr(comparison, "comfy_preflight_ok", lambda *a, **k: True)
    monkeypatch.setattr(comparison.comfy_client, "generate_for_candidate", lambda *a, **k: fake_generate(**k))

    summary = comparison.run_custom_queue_batch(
        profile="5070",
        candidate_ids=["wan22"],
        prompt_texts=["one", "two"],
        iterations=2,
        base_seed=10,
    )
    assert summary["prompt_set_id"] == "custom_queue"
    assert summary["totals"]["attempted"] == 4
    assert summary["totals"]["ok"] == 4
    assert len(calls) == 4


def test_comparison_queue_run_endpoint() -> None:
    from fastapi.testclient import TestClient

    from workbench.app import app

    client = TestClient(app)
    with patch("workbench.app.comparison.run_custom_queue_batch") as mock_run:
        mock_run.return_value = {"totals": {"attempted": 1, "ok": 1}}
        resp = client.post(
            "/api/comparison/queue-run",
            json={
                "profile": "5070",
                "candidate_ids": ["wan22"],
                "prompts": ["test prompt"],
                "iterations": 1,
                "async_job": False,
            },
        )
    assert resp.status_code == 200
    assert resp.json()["status"] == "completed"
