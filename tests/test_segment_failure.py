from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from film_pipeline import comfy_client, segment_run
from film_pipeline.settings import repo_root


@pytest.fixture(autouse=True)
def _segment_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    monkeypatch.setattr(segment_run, "_projects_root", lambda: tmp_path)
    monkeypatch.setattr(segment_run.comfy_client, "ping", lambda *a, **k: True)
    wf = repo_root() / "workflows/wan22/ti2v_5b_smoke.json"
    monkeypatch.setattr(segment_run, "workflow_path_for_candidate", lambda _cid: wf)
    monkeypatch.setattr(segment_run, "chain_i2v_workflow_path_for_profile", lambda _p: wf)

    def fake_discard(source, dest, *, discard_frames):
        Path(dest).write_bytes(b"trimmed")
        return Path(dest)

    monkeypatch.setattr(segment_run, "discard_trailing_frames", fake_discard)
    yield tmp_path
    get_settings.cache_clear()


def _error_history() -> dict:
    return {
        "outputs": {},
        "status": {
            "status_str": "error",
            "completed": False,
            "messages": [
                ["execution_start", {"prompt_id": "p1"}],
                [
                    "execution_error",
                    {
                        "prompt_id": "p1",
                        "node_id": "21",
                        "node_type": "VAEDecode",
                        "exception_type": "RuntimeError",
                        "exception_message": "channel mismatch 48 vs 16",
                        "traceback": ["Traceback (most recent call last):"],
                    },
                ],
            ],
        },
    }


def _ok_history(path: str) -> dict:
    return {
        "outputs": {"5": {"videos": [{"filename": Path(path).name, "subfolder": "video", "type": "output"}]}},
        "status": {"status_str": "success", "completed": True, "messages": []},
    }


def test_history_failure_reads_execution_error() -> None:
    failure = comfy_client.history_failure(_error_history())
    assert failure == {
        "node_id": "21",
        "node_type": "VAEDecode",
        "exception_type": "RuntimeError",
        "exception_message": "channel mismatch 48 vs 16",
    }


def test_history_failure_none_on_success() -> None:
    assert comfy_client.history_failure(_ok_history("seg.mp4")) is None
    assert comfy_client.history_failure({}) is None


def test_errored_history_marks_segment_failed_and_skips_stitch(monkeypatch, _segment_env: Path) -> None:
    def fake_gen(*_a, **_k):
        return {"prompt_id": "p1", "output_path": None, "history": _error_history(), "wall_seconds": 1.0,
                "comfyui_url": "http://127.0.0.1:8188"}

    monkeypatch.setattr(segment_run.comfy_client, "generate_for_candidate_with_workflow", fake_gen)
    summary = segment_run.run_segment_batch(
        profile="spark", candidate_id="wan22_14b", execution_mode="concurrent",
        base_prompt="shot", target_duration_s=8, segment_duration_s=4, stitch=True,
    )
    assert summary["totals"]["attempted"] == 2
    assert summary["totals"]["ok"] == 0
    assert summary["totals"]["failed"] == 2
    assert summary["stitched"] is False
    assert summary["stitch_error"] and "failed" in summary["stitch_error"]
    seg0 = summary["segments"][0]
    assert seg0["ok"] is False
    assert seg0["comfy_status"] == "error"
    assert seg0["comfy_error"]["node_id"] == "21"
    assert "channel mismatch" in seg0["error"]

    manifest = json.loads((_segment_env / summary["project_id"] / "manifest.json").read_text())
    assert manifest["segments"][0]["comfy_status"] == "error"
    history_file = _segment_env / summary["project_id"] / "segments" / "000" / "comfy_history.json"
    saved = json.loads(history_file.read_text())
    assert saved["comfy_prompt_id"] == "p1"
    assert saved["status"]["status_str"] == "error"
    assert "prompt" not in saved


def test_success_without_file_on_disk_is_not_ok(monkeypatch, _segment_env: Path) -> None:
    def fake_gen(*_a, **_k):
        return {"prompt_id": "p2", "output_path": None, "history": {"outputs": {}, "status": {
            "status_str": "success", "completed": True, "messages": []}},
            "wall_seconds": 300.0, "comfyui_url": "http://127.0.0.1:8188"}

    monkeypatch.setattr(segment_run.comfy_client, "generate_for_candidate_with_workflow", fake_gen)
    summary = segment_run.run_segment_batch(
        profile="spark", candidate_id="wan22_14b", execution_mode="chain",
        base_prompt="shot", target_duration_s=8, segment_duration_s=4, stitch=True,
    )
    seg0 = summary["segments"][0]
    assert seg0["ok"] is False
    assert seg0["comfy_status"] == "success"
    assert seg0["comfy_error"]["reason"] == "no_output_on_disk"
    assert summary["segments"][1]["ok"] is False
    assert summary["stitched"] is False


def test_http_rejection_body_is_kept(monkeypatch, _segment_env: Path) -> None:
    request = httpx.Request("POST", "http://127.0.0.1:8188/prompt")

    def fake_gen(*_a, **_k):
        raise httpx.HTTPStatusError(
            "400 Bad Request",
            request=request,
            response=httpx.Response(400, text='{"error": "Value not in list: format"}', request=request),
        )

    monkeypatch.setattr(segment_run.comfy_client, "generate_for_candidate_with_workflow", fake_gen)
    summary = segment_run.run_segment_batch(
        profile="spark", candidate_id="wan22_14b", execution_mode="concurrent",
        base_prompt="shot", target_duration_s=4, segment_duration_s=4, stitch=True,
    )
    seg0 = summary["segments"][0]
    assert seg0["ok"] is False
    assert seg0["comfy_status"] == "rejected"
    assert seg0["comfy_error"]["http_status"] == 400
    assert "Value not in list: format" in seg0["error"]


def _patch_two_segment_gen(monkeypatch, _segment_env: Path, *, fail_index: int | None, stitched_calls: list) -> None:
    def fake_gen(*_a, **k):
        idx = int(k.get("emit_extra", {}).get("segment_index", 0))
        if idx == fail_index:
            return {"prompt_id": f"p{idx}", "output_path": None, "history": _error_history(),
                    "wall_seconds": 1.0, "comfyui_url": "http://127.0.0.1:8188"}
        clip = _segment_env / f"clip_{idx}.mp4"
        clip.write_bytes(b"v")
        return {"prompt_id": f"p{idx}", "output_path": clip.name,
                "history": _ok_history(clip.name), "wall_seconds": 1.0,
                "comfyui_url": "http://127.0.0.1:8188"}

    monkeypatch.setattr(segment_run.comfy_client, "generate_for_candidate_with_workflow", fake_gen)
    monkeypatch.setattr(segment_run, "resolve_comfy_output_path", lambda rel: _segment_env / str(rel))
    monkeypatch.setattr(
        segment_run, "stitch_segments",
        lambda paths, master: stitched_calls.append([str(p) for p in paths]),
    )


def test_partial_success_skips_stitch(monkeypatch, _segment_env: Path) -> None:
    stitched_calls: list = []
    _patch_two_segment_gen(monkeypatch, _segment_env, fail_index=1, stitched_calls=stitched_calls)
    summary = segment_run.run_segment_batch(
        profile="spark", candidate_id="wan22_14b", execution_mode="concurrent",
        base_prompt="shot", target_duration_s=8, segment_duration_s=4, stitch=True,
    )
    assert summary["totals"]["attempted"] == 2
    assert summary["totals"]["ok"] == 1
    assert summary["totals"]["failed"] == 1
    assert stitched_calls == []
    assert summary["stitched"] is False
    assert "1 of 2 segments failed" in summary["stitch_error"]


def test_all_ok_segments_stitch(monkeypatch, _segment_env: Path) -> None:
    stitched_calls: list = []
    _patch_two_segment_gen(monkeypatch, _segment_env, fail_index=None, stitched_calls=stitched_calls)
    summary = segment_run.run_segment_batch(
        profile="spark", candidate_id="wan22_14b", execution_mode="concurrent",
        base_prompt="shot", target_duration_s=8, segment_duration_s=4, stitch=True,
    )
    assert summary["totals"]["ok"] == 2
    assert len(stitched_calls) == 1
    assert summary["stitched"] is True
    assert summary["stitch_error"] is None


def test_stitch_segments_refuses_missing_file(tmp_path: Path) -> None:
    present = tmp_path / "a.mp4"
    present.write_bytes(b"v")
    with pytest.raises(FileNotFoundError):
        segment_run.stitch_segments([present, tmp_path / "missing.mp4"], tmp_path / "master.mp4")


def test_stitch_ok_row_without_output_path_sets_error(monkeypatch, _segment_env: Path) -> None:
    pid = "stitch-gap"
    project_dir = _segment_env / pid
    project_dir.mkdir()
    new_clip = _segment_env / "new.mp4"
    new_clip.write_bytes(b"v")
    kept = _segment_env / "kept.mp4"
    kept.write_bytes(b"v")
    manifest = {
        "project_id": pid,
        "profile": "spark",
        "candidate_id": "wan22_14b",
        "segment_count": 2,
        "segments": [
            {"index": 0, "ok": False, "output_path": None},
            {"index": 1, "ok": True, "output_path": "video/seg_001.mp4"},
        ],
    }
    (project_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def fake_gen(*_a, **_k):
        return {
            "prompt_id": "p0",
            "output_path": str(new_clip),
            "history": {},
            "wall_seconds": 1.0,
            "comfyui_url": "http://127.0.0.1:8188",
        }

    def resolve(raw):
        if raw == "video/seg_001.mp4":
            return kept
        path = Path(str(raw))
        return path if path.is_file() else None

    monkeypatch.setattr(segment_run.comfy_client, "generate_for_candidate_with_workflow", fake_gen)
    monkeypatch.setattr(segment_run, "resolve_comfy_output_path", resolve)
    monkeypatch.setattr(segment_run, "stitch_segments", lambda *_a, **_k: None)
    summary = segment_run.run_segment_batch(
        profile="spark",
        candidate_id="wan22_14b",
        execution_mode="chain",
        base_prompt="shot",
        target_duration_s=8,
        segment_duration_s=4,
        project_id=pid,
        stitch=True,
        start_segment_index=0,
        end_segment_index=0,
    )
    assert summary["stitch_error"] is None or "segment files missing" not in summary["stitch_error"]

    gap = {
        "project_id": pid,
        "profile": "spark",
        "candidate_id": "wan22_14b",
        "segment_count": 2,
        "segments": [
            {"index": 0, "ok": False, "output_path": None},
            {"index": 1, "ok": True},
        ],
    }
    (project_dir / "manifest.json").write_text(json.dumps(gap), encoding="utf-8")
    summary = segment_run.run_segment_batch(
        profile="spark",
        candidate_id="wan22_14b",
        execution_mode="chain",
        base_prompt="shot",
        target_duration_s=8,
        segment_duration_s=4,
        project_id=pid,
        stitch=True,
        start_segment_index=0,
        end_segment_index=0,
    )
    assert isinstance(summary["stitch_error"], str)
    assert "missing" in summary["stitch_error"]
