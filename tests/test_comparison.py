from __future__ import annotations

from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from film_pipeline import comparison
from film_pipeline.ledger import emit_model_comparison
from workbench.app import app


def test_emit_model_comparison_payload_shape(repo_tmp) -> None:
    captured: dict = {}

    def fake_post(payload: dict) -> tuple[int, dict]:
        captured.update(payload)
        return 201, {"status": "inserted"}

    with patch("film_pipeline.ledger._post_event", side_effect=fake_post):
        result = emit_model_comparison(
            candidate_id="wan22",
            host_profile="5070",
            tier="preview",
            gpu_seconds=12.5,
            wall_seconds=12.5,
            extra={
                "prompt_set_id": "smoke_one",
                "prompt_id": "ocean-sunset",
                "seed": 42,
                "comparison_job_id": "job-1",
            },
            scene_id="ocean-sunset",
            condition="comparison",
        )
    assert result.get("event_id")
    payload = captured
    assert payload["event_type"] == "model_comparison"
    assert payload["model"] == "wan22"
    assert payload["tier"] == "preview"
    assert payload["gpu_seconds"] == 12.5
    assert payload["wall_seconds"] == 12.5
    extra = payload.get("extra") or {}
    assert extra.get("model_candidate") == "wan22"
    assert extra.get("prompt_set_id") == "smoke_one"
    assert extra.get("prompt_id") == "ocean-sunset"
    assert extra.get("seed") == 42
    assert extra.get("comparison_job_id") == "job-1"


def test_comparison_run_batch_emits_via_comfy(repo_tmp) -> None:
    fake_gen = {
        "wall_seconds": 3.0,
        "output_path": "out/clip.mp4",
        "event_id": "ev-99",
        "prompt_id": "p-comfy",
        "history": {},
    }
    with patch("film_pipeline.comparison.comfy_preflight_ok", return_value=True):
        with patch(
            "film_pipeline.comparison.comfy_client.generate_for_candidate",
            return_value=fake_gen,
        ) as mock_gen:
            summary = comparison.run_comparison_batch(
                profile="5070",
                candidate_ids=["wan22"],
                prompt_set_id="smoke_one",
                comparison_job_id="job-abc",
            )
    mock_gen.assert_called_once()
    assert mock_gen.call_args.args[0] == "wan22"
    kwargs = mock_gen.call_args.kwargs
    assert kwargs["host_profile"] == "5070"
    assert kwargs["prompt_set_id"] == "smoke_one"
    assert kwargs["comparison_job_id"] == "job-abc"
    assert kwargs["output_basename"] == "wan22_smoke_0"
    assert kwargs["tier"] == "preview"
    assert summary["totals"]["ok"] == 1
    assert summary["runs"][0]["event_id"] == "ev-99"


def test_comparison_run_batch_comfy_unavailable() -> None:
    with patch("film_pipeline.comparison.comfy_preflight_ok", return_value=False):
        try:
            comparison.run_comparison_batch(profile="5070", candidate_ids=["wan22"])
            assert False, "expected ComfyUnavailableError"
        except comparison.ComfyUnavailableError:
            pass


def test_comparison_run_endpoint_400_invalid_candidate() -> None:
    client = TestClient(app)
    resp = client.post(
        "/api/comparison/run",
        json={"profile": "5070", "candidate_ids": ["hunyuan"]},
    )
    assert resp.status_code == 400
    detail = resp.json()["detail"].lower()
    assert "hunyuan" in detail or "not allowed" in detail


def test_comparison_run_batch_continues_after_comfy_http_error() -> None:
    with patch("film_pipeline.comparison.comfy_preflight_ok", return_value=True):
        with patch(
            "film_pipeline.comparison.comfy_client.generate_for_candidate",
            side_effect=httpx.HTTPError("ComfyUI error"),
        ):
            with patch("film_pipeline.comparison.emit_model_comparison") as mock_emit:
                summary = comparison.run_comparison_batch(
                    profile="5070",
                    candidate_ids=["wan22"],
                    prompt_set_id="smoke_one",
                )
    assert summary["totals"]["failed"] == 1
    mock_emit.assert_called()
    assert mock_emit.call_args.kwargs.get("outcome") == "failed"


def test_comparison_run_endpoint_502_when_comfy_down() -> None:
    client = TestClient(app)
    with patch("workbench.app.comparison.run_comparison_batch") as mock_run:
        mock_run.side_effect = comparison.ComfyUnavailableError("ComfyUI is not reachable")
        resp = client.post(
            "/api/comparison/run",
            json={"profile": "5070", "candidate_ids": ["wan22"]},
        )
    assert resp.status_code == 502


def test_comparison_run_endpoint_success() -> None:
    client = TestClient(app)
    summary = {
        "profile": "5070",
        "prompt_set_id": "smoke_one",
        "runs": [],
        "totals": {"attempted": 0, "ok": 0, "failed": 0},
    }
    with patch("workbench.app.comparison.run_comparison_batch", return_value=summary):
        resp = client.post(
            "/api/comparison/run",
            json={"profile": "5070", "candidate_ids": ["wan22"]},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "completed"
    assert "job_id" in body
    assert body["summary"]["prompt_set_id"] == "smoke_one"


def test_job_status_after_run() -> None:
    client = TestClient(app)
    summary = {"profile": "5070", "prompt_set_id": "smoke_one", "runs": [], "totals": {}}
    with patch("workbench.app.comparison.run_comparison_batch", return_value=summary):
        resp = client.post(
            "/api/comparison/run",
            json={"profile": "5070", "candidate_ids": ["wan22"]},
        )
    job_id = resp.json()["job_id"]
    job_resp = client.get(f"/api/jobs/{job_id}")
    assert job_resp.status_code == 200
    assert job_resp.json()["status"] == "completed"


def test_comparison_results_rows_joins_rubric() -> None:
    events = [
        {
            "event_type": "model_comparison",
            "event_id": "e1",
            "tier": "preview",
            "model": "wan22",
            "wall_seconds": 10,
            "gpu_seconds": 10,
            "extra": {
                "prompt_id": "ocean-sunset",
                "seed": 42,
                "model_candidate": "wan22",
            },
        },
        {
            "event_type": "rubric_score",
            "extra": {"scene_id": "ocean-sunset", "score": 4, "iteration": 1, "dimension": "visual"},
        },
    ]
    rows = comparison.comparison_result_rows(events)
    assert len(rows) == 1
    assert rows[0]["candidate_id"] == "wan22"
    assert rows[0]["mean_rubric"] == 4.0


def test_comparison_rubric_by_event_id_not_prompt_id(repo_tmp) -> None:
    events = [
        {
            "event_type": "model_comparison",
            "event_id": "ev-wan21",
            "model": "wan21",
            "extra": {"prompt_id": "cafe-short", "model_candidate": "wan21"},
        },
        {
            "event_type": "model_comparison",
            "event_id": "ev-wan22",
            "model": "wan22",
            "extra": {"prompt_id": "cafe-short", "model_candidate": "wan22"},
        },
        {
            "event_type": "rubric_score",
            "extra": {
                "scene_id": "cafe-short",
                "comparison_event_id": "ev-wan21",
                "score": 3,
                "dimension": "visual",
            },
        },
        {
            "event_type": "rubric_score",
            "extra": {
                "scene_id": "cafe-short",
                "comparison_event_id": "ev-wan22",
                "score": 5,
                "dimension": "visual",
            },
        },
    ]
    rows = comparison.comparison_result_rows(events)
    by_id = {r["event_id"]: r for r in rows}
    assert by_id["ev-wan21"]["mean_rubric"] == 3.0
    assert by_id["ev-wan22"]["mean_rubric"] == 5.0


def test_comparison_uses_per_prompt_variant(repo_tmp) -> None:
    with patch("film_pipeline.comparison.comfy_preflight_ok", return_value=True):
        with patch(
            "film_pipeline.comparison.comfy_client.generate_for_candidate",
            return_value={"wall_seconds": 1.0, "event_id": "x"},
        ) as mock_gen:
            comparison.run_comparison_batch(
                profile="5070",
                candidate_ids=["wan22"],
                prompt_set_id="midterm",
            )
    variants = [c.kwargs.get("prompting_variant") for c in mock_gen.call_args_list]
    assert "short" in variants
    assert "cinematic_vocab" in variants
    assert "shot_list" in variants


def test_comparison_export_csv_header() -> None:
    body = comparison.comparison_export_csv([])
    assert "vram_peak_mb" in body.splitlines()[0]
    assert "host_profile" in body.splitlines()[0]
