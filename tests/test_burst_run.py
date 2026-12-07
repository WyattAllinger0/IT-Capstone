from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from film_pipeline import burst_run
from film_pipeline.settings import repo_root

PROMPTS = ["Rooftop chase, wide.", "Close on the courier."]


@pytest.fixture(autouse=True)
def clear_settings_cache() -> None:
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def burst_env(monkeypatch, tmp_path: Path):
    """Burst loop wired to a fake Comfy that records every call."""
    workflow = repo_root() / "workflows/wan22/t2v_14b_production.json"
    monkeypatch.setattr(burst_run, "bursts_root", lambda: tmp_path / "bursts")
    monkeypatch.setattr(burst_run, "comfy_preflight_ok", lambda *a, **k: True)
    monkeypatch.setattr(burst_run, "validate_candidate", lambda *a, **k: None)
    monkeypatch.setattr(burst_run, "workflow_path_for_candidate", lambda _cid: workflow)
    monkeypatch.setattr(burst_run, "candidate_report_tier", lambda *a, **k: "production")
    monkeypatch.setattr(burst_run, "comparison_worker_count", lambda _p: 3)
    monkeypatch.setattr(burst_run, "admission_gate_for_profile", lambda _p: None)
    monkeypatch.setattr(burst_run, "estimate_job_gb", lambda *a, **k: 1.0)
    monkeypatch.setattr(
        burst_run, "resolve_comfy_url", lambda *a, **k: "http://127.0.0.1:8188"
    )
    monkeypatch.setattr(burst_run, "resolve_comfy_output_path", lambda rel: None)

    calls: list[dict] = []

    def fake_generate(_candidate_id, workflow_json, prompt, **kwargs):
        calls.append({"prompt": prompt, "workflow": workflow_json, **kwargs})
        return {
            "prompt_id": f"comfy-{len(calls)}",
            "output_path": f"video/{kwargs['output_basename']}.mp4",
            "wall_seconds": 1.0,
            "comfyui_url": "http://127.0.0.1:8188",
            "event_id": f"ev-{len(calls)}",
            "comfy_status": "success",
            "comfy_error": None,
        }

    monkeypatch.setattr(
        burst_run.comfy_client, "generate_for_candidate_with_workflow", fake_generate
    )
    return calls, tmp_path


def _run(**overrides):
    params = {
        "profile": "spark",
        "candidate_id": "wan22_14b",
        "prompt_texts": PROMPTS,
        "base_seed": 500,
        "max_iterations": 2,
    }
    params.update(overrides)
    return burst_run.run_burst_loop(**params)


def test_prompt_specs_and_basenames() -> None:
    specs = burst_run.build_prompt_specs(["Rooftop chase, wide.", "  ", "Close on it."])
    assert [s["label"] for s in specs] == ["p01", "p02"]
    assert specs[0]["folder"] == "p01_rooftop-chase-wide"
    assert (
        burst_run.clip_basename("run1", specs[0], 7, 134)
        == "run1/p01_rooftop-chase-wide/run1_p01_i0007_s134"
    )


def test_build_prompt_specs_rejects_empty() -> None:
    with pytest.raises(burst_run.BurstRunError):
        burst_run.build_prompt_specs(["   ", ""])


def test_round_robin_order_and_unique_seeds(burst_env) -> None:
    calls, _ = burst_env
    summary = _run()

    assert summary["totals"]["clips_ok"] == 4
    assert summary["totals"]["iterations_completed"] == 2
    assert summary["stop_reason"] == "max_iterations"
    # Seeds are handed out in submission order, so sorting by seed replays it:
    # take 1 of every prompt is submitted before take 2 of any prompt.
    submitted = sorted(
        (
            call["seed"],
            call["output_basename"].split("/")[1].split("_")[0],
            call["emit_extra"]["iteration"],
        )
        for call in calls
    )
    assert submitted == [
        (500, "p01", 1),
        (501, "p02", 1),
        (502, "p01", 2),
        (503, "p02", 2),
    ]


def test_per_prompt_folders_and_clip_rows(burst_env) -> None:
    _, tmp_path = burst_env
    summary = _run()
    run_dir = Path(summary["run_dir"])

    prompts_map = json.loads((run_dir / "prompts.json").read_text(encoding="utf-8"))
    assert [p["text"] for p in prompts_map["prompts"]] == PROMPTS

    for prompt_row in summary["prompts"]:
        assert prompt_row["clips_ok"] == 2
        clips_file = run_dir / "prompts" / prompt_row["folder"] / "clips.jsonl"
        rows = [json.loads(line) for line in clips_file.read_text().splitlines()]
        assert len(rows) == 2
        assert {row["iteration"] for row in rows} == {1, 2}
        assert all(row["ok"] for row in rows)

    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "completed"
    assert manifest["clip_output_root"] == f"video/{summary['run_slug']}"


def test_max_clips_caps_the_run(burst_env) -> None:
    calls, _ = burst_env
    summary = _run(max_iterations=None, max_clips=3)
    assert len(calls) == 3
    assert summary["totals"]["attempted"] == 3
    assert summary["stop_reason"] == "max_clips"


def test_stop_event_ends_an_unbounded_run(burst_env) -> None:
    calls, _ = burst_env
    stop = threading.Event()
    original = burst_run.comfy_client.generate_for_candidate_with_workflow

    def stop_after_two(*args, **kwargs):
        result = original(*args, **kwargs)
        if len(calls) >= 2:
            stop.set()
        return result

    burst_run.comfy_client.generate_for_candidate_with_workflow = stop_after_two
    try:
        summary = _run(max_iterations=None, stop_event=stop)
    finally:
        burst_run.comfy_client.generate_for_candidate_with_workflow = original

    assert summary["status"] == "stopped"
    assert summary["stop_reason"] == "operator_stop"
    # In-flight clips are drained, so what started is recorded.
    assert summary["totals"]["attempted"] == len(calls)
    assert summary["totals"]["attempted"] >= 2


def test_failures_are_recorded_and_the_loop_continues(burst_env, monkeypatch) -> None:
    calls, _ = burst_env

    def flaky(_candidate_id, _workflow, prompt, **kwargs):
        calls.append({"prompt": prompt, **kwargs})
        if len(calls) == 1:
            raise TimeoutError("comfy timed out")
        return {
            "prompt_id": "comfy",
            "output_path": f"video/{kwargs['output_basename']}.mp4",
            "wall_seconds": 1.0,
            "comfyui_url": "http://127.0.0.1:8188",
            "event_id": "ev",
            "comfy_status": "success",
            "comfy_error": None,
        }

    monkeypatch.setattr(
        burst_run.comfy_client, "generate_for_candidate_with_workflow", flaky
    )
    summary = _run()
    assert summary["totals"]["clips_failed"] == 1
    assert summary["totals"]["clips_ok"] == 3
    manifest = json.loads(
        (Path(summary["run_dir"]) / "manifest.json").read_text(encoding="utf-8")
    )
    assert "comfy timed out" in str(manifest["last_error"])


def test_run_aborts_after_consecutive_failures(burst_env, monkeypatch) -> None:
    calls, _ = burst_env

    def always_fails(_candidate_id, _workflow, prompt, **kwargs):
        calls.append({"prompt": prompt, **kwargs})
        raise TimeoutError("comfy down")

    monkeypatch.setattr(
        burst_run.comfy_client, "generate_for_candidate_with_workflow", always_fails
    )
    summary = _run(max_iterations=None)
    assert summary["stop_reason"] == "consecutive_failures"
    # The threshold plus whatever was already in flight when it tripped.
    assert burst_run.MAX_CONSECUTIVE_FAILURES <= summary["totals"]["clips_failed"] <= (
        burst_run.MAX_CONSECUTIVE_FAILURES + 3
    )


def test_comfy_error_status_counts_as_failure(burst_env, monkeypatch) -> None:
    def errored(_candidate_id, _workflow, _prompt, **kwargs):
        return {
            "prompt_id": "comfy",
            "output_path": None,
            "wall_seconds": 1.0,
            "comfyui_url": "http://127.0.0.1:8188",
            "event_id": "ev",
            "comfy_status": "error",
            "comfy_error": {"exception_message": "OOM"},
        }

    monkeypatch.setattr(
        burst_run.comfy_client, "generate_for_candidate_with_workflow", errored
    )
    summary = _run(max_iterations=1)
    assert summary["totals"]["clips_ok"] == 0
    assert summary["totals"]["clips_failed"] == 2


def test_t2v_ignores_reference_paths(burst_env, tmp_path) -> None:
    ref = tmp_path / "anchor.png"
    ref.write_bytes(b"anchor-bytes")
    summary = _run(
        max_iterations=1,
        reference_image=str(ref),
        per_prompt_reference_images={0: str(ref)},
    )
    assert summary["conditioning"] == "t2v"
    assert summary["reference_ignored"] is True
    assert summary["reference_image_staged"] is None


def test_burst_conditioning_mode() -> None:
    assert burst_run.burst_conditioning_mode("wan22_14b") == "t2v"
    assert burst_run.burst_conditioning_mode("wan22_14b_i2v") == "i2v_ref"


def test_reference_image_is_staged_and_injected(burst_env, monkeypatch, tmp_path) -> None:
    calls, _ = burst_env
    ref = tmp_path / "anchor.png"
    ref.write_bytes(b"anchor-bytes")
    override = tmp_path / "rooftop.png"
    override.write_bytes(b"rooftop-bytes")
    monkeypatch.setenv("COMFY_INPUT_DIR", str(tmp_path / "comfy-input"))
    i2v_wf = repo_root() / "workflows/wan22/i2v_14b_reference.json"
    monkeypatch.setattr(burst_run, "workflow_path_for_candidate", lambda _cid: i2v_wf)

    summary = _run(
        candidate_id="wan22_14b_i2v",
        max_iterations=1,
        reference_image=str(ref),
        per_prompt_reference_images={1: str(override)},
    )
    assert summary["reference_loaders"] == 1
    assert summary["reference_image_staged"].startswith("film-refs/")

    injected = {}
    for call in calls:
        label = call["output_basename"].split("/")[1][:3]
        loader = [
            node
            for node in call["workflow"].values()
            if node.get("class_type") == "LoadImage"
        ][0]
        injected[label] = loader["inputs"]["image"]
    assert injected["p01"].endswith("_anchor.png")
    assert injected["p02"].endswith("_rooftop.png")


def test_reference_override_for_unknown_prompt_is_rejected(burst_env, tmp_path) -> None:
    ref = tmp_path / "anchor.png"
    ref.write_bytes(b"x")
    with pytest.raises(burst_run.BurstRunError):
        _run(
            candidate_id="wan22_14b_i2v",
            max_iterations=1,
            per_prompt_reference_images={9: str(ref)},
        )


def test_invalid_run_slug_is_rejected() -> None:
    with pytest.raises(burst_run.BurstRunError):
        burst_run.validate_run_slug("../escape")


def test_burst_run_endpoint_starts_a_job(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from workbench.app import app

    started: dict = {}

    def fake_loop(**kwargs):
        started.update(kwargs)
        return {"totals": {"clips_ok": 0}}

    monkeypatch.setattr(burst_run, "run_burst_loop", fake_loop)
    client = TestClient(app)
    resp = client.post(
        "/api/film/burst-run",
        json={"profile": "spark", "prompts": PROMPTS, "max_clips": 1},
    )
    assert resp.status_code == 200
    body = resp.json()
    # candidate_id and stop_mode come from spark.yaml burst_defaults.
    assert body["candidate_id"] == "wan22_14b"
    assert body["stop_mode"] == "drain"
    assert body["run_slug"].startswith("burst_")


def test_burst_run_endpoint_rejects_unknown_candidate() -> None:
    from fastapi.testclient import TestClient

    from workbench.app import app

    client = TestClient(app)
    resp = client.post(
        "/api/film/burst-run",
        json={"profile": "spark", "candidate_id": "nope", "prompts": PROMPTS},
    )
    assert resp.status_code == 400
    assert "not allowed" in resp.json()["detail"]


def test_burst_run_endpoint_requires_a_candidate_somewhere() -> None:
    from fastapi.testclient import TestClient

    from workbench.app import app

    client = TestClient(app)
    resp = client.post("/api/film/burst-run", json={"profile": "mac", "prompts": PROMPTS})
    assert resp.status_code == 400
    assert "burst_defaults" in resp.json()["detail"]


def test_burst_defaults_endpoint() -> None:
    from fastapi.testclient import TestClient

    from workbench.app import app

    client = TestClient(app)
    resp = client.get("/api/film/burst-defaults?profile=spark")
    assert resp.status_code == 200
    body = resp.json()
    assert body["candidate_id"] == "wan22_14b"
    assert body["conditioning"] == "t2v"
    assert body["reference_image_required"] is False


def test_burst_detail_endpoint_404s_for_unknown_run(burst_env) -> None:
    from fastapi.testclient import TestClient

    from workbench.app import app

    client = TestClient(app)
    assert client.get("/api/film/burst-runs/does-not-exist").status_code == 404
    assert client.get("/api/film/burst-runs/..%2Fescape").status_code in (400, 404)


def test_list_and_detail_read_manifests(burst_env) -> None:
    summary = _run()
    runs = burst_run.list_burst_runs()
    assert [r["run_slug"] for r in runs] == [summary["run_slug"]]
    assert runs[0]["clips_ok"] == 4

    detail = burst_run.burst_run_detail(summary["run_slug"], recent_clips=3)
    assert detail["manifest"]["run_slug"] == summary["run_slug"]
    assert len(detail["recent_clips"]) == 3
