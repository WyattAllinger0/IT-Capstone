from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from film_pipeline import segment_run
from film_pipeline.segment_manifest import SegmentResumeError, validate_resume_params
from film_pipeline.settings import repo_root


@pytest.fixture(autouse=True)
def clear_settings_cache() -> None:
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_validate_resume_requires_chain_for_partial() -> None:
    with pytest.raises(SegmentResumeError, match="chain"):
        validate_resume_params(
            execution_mode="concurrent",
            start_segment_index=2,
            end_segment_index=2,
            segment_count=5,
            preserve_after_end=True,
            existing_manifest={"segment_count": 5, "profile": "spark", "candidate_id": "wan22_14b", "segments": []},
            profile="spark",
            candidate_id="wan22_14b",
        )


def test_resume_single_segment_preserves_tail(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(segment_run, "_projects_root", lambda: tmp_path)
    monkeypatch.setattr(segment_run.comfy_client, "ping", lambda *a, **k: True)
    wf = repo_root() / "workflows/wan22/ti2v_5b_smoke.json"
    monkeypatch.setattr(segment_run, "workflow_path_for_candidate", lambda _cid: wf)
    monkeypatch.setattr(segment_run, "chain_i2v_workflow_path_for_profile", lambda _p: wf)

    pid = "resume-test"
    project_dir = tmp_path / pid
    segments_dir = project_dir / "segments"
    segments_dir.mkdir(parents=True)
    prev_clip = tmp_path / "prev.mp4"
    prev_clip.write_bytes(b"v")
    new_clip = tmp_path / "new.mp4"
    calls: list[int] = []

    def fake_gen(_candidate_id, _workflow, *_a, **k):
        idx = int(k.get("emit_extra", {}).get("segment_index", -1))
        calls.append(idx)
        path = new_clip if idx == 1 else prev_clip
        path.write_bytes(b"v")
        return {
            "output_path": str(path),
            "wall_seconds": 1.0,
            "comfyui_url": "http://127.0.0.1:8188",
            "event_id": "ev",
            "history": {},
        }

    monkeypatch.setattr(segment_run, "resolve_comfy_output_path", lambda p: Path(str(p)))
    monkeypatch.setattr(segment_run.comfy_client, "generate_for_candidate_with_workflow", fake_gen)
    tail_calls: list[int] = []

    def fake_tail(*_a, **_k):
        tail_calls.append(1)

    monkeypatch.setattr(segment_run, "extract_tail_clip", fake_tail)

    manifest = {
        "project_id": pid,
        "profile": "spark",
        "candidate_id": "wan22_14b",
        "segment_count": 3,
        "segments": [
            {"index": 0, "ok": True, "output_path": str(prev_clip)},
            {"index": 1, "ok": False, "output_path": None},
            {"index": 2, "ok": True, "output_path": str(prev_clip)},
        ],
    }
    (project_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    summary = segment_run.run_segment_batch(
        profile="spark",
        candidate_id="wan22_14b",
        execution_mode="chain",
        base_prompt="test",
        target_duration_s=12,
        segment_duration_s=4,
        project_id=pid,
        stitch=False,
        start_segment_index=1,
        end_segment_index=1,
    )
    assert calls == [1]
    assert len(tail_calls) == 1
    assert summary["totals"]["attempted"] == 1
    assert summary["segments"][2]["ok"] is True
    assert summary["continuity_warnings"]


def test_list_segment_projects_api() -> None:
    from fastapi.testclient import TestClient

    from workbench.app import app

    client = TestClient(app)
    with patch(
        "workbench.app.list_segment_projects",
        return_value=[{"project_id": "p1", "ok_count": 1, "segment_count": 2}],
    ):
        resp = client.get("/api/film/segment-projects")
    assert resp.status_code == 200
    assert resp.json()["projects"][0]["project_id"] == "p1"
