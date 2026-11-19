from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from film_pipeline import segment_run
from film_pipeline.settings import repo_root


@pytest.fixture(autouse=True)
def clear_settings_cache() -> None:
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_segment_run_concurrent_batch(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(segment_run, "_projects_root", lambda: tmp_path)
    monkeypatch.setattr(segment_run.comfy_client, "ping", lambda *a, **k: True)
    wf = repo_root() / "workflows/wan22/ti2v_5b_smoke.json"

    def fake_gen(*_a, **_k):
        return {
            "output_path": "video/seg_test.mp4",
            "wall_seconds": 2.0,
            "comfyui_url": "http://127.0.0.1:8188",
            "event_id": "ev-seg",
        }

    monkeypatch.setattr(segment_run, "workflow_path_for_candidate", lambda _cid: wf)
    monkeypatch.setattr(
        segment_run,
        "resolve_comfy_output_path",
        lambda rel: tmp_path / "video" / "seg_test.mp4",
    )
    monkeypatch.setattr(segment_run.comfy_client, "generate_for_candidate_with_workflow", fake_gen)
    clip = tmp_path / "video" / "seg_test.mp4"
    clip.parent.mkdir(parents=True, exist_ok=True)
    clip.write_bytes(b"v")

    summary = segment_run.run_segment_batch(
        profile="spark",
        candidate_id="wan22_14b",
        execution_mode="concurrent",
        base_prompt="test shot",
        target_duration_s=8,
        segment_duration_s=4,
        stitch=False,
    )
    assert summary["totals"]["attempted"] == 2
    assert summary["totals"]["ok"] == 2
    assert (tmp_path / summary["project_id"] / "manifest.json").is_file()


def test_segment_run_chain_extracts_tail_before_second_segment(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(segment_run, "_projects_root", lambda: tmp_path)
    monkeypatch.setattr(segment_run.comfy_client, "ping", lambda *a, **k: True)
    wf = repo_root() / "workflows/wan22/ti2v_5b_smoke.json"
    monkeypatch.setattr(segment_run, "workflow_path_for_candidate", lambda _cid: wf)
    monkeypatch.setattr(
        segment_run,
        "chain_i2v_workflow_path_for_profile",
        lambda _p: wf,
    )
    tail_extracts: list[Path] = []
    discard_calls: list[tuple[Path, Path, int]] = []
    segment_indices: list[int] = []

    def fake_gen(_candidate_id, _workflow, *_a, **k):
        segment_indices.append(int(k.get("emit_extra", {}).get("segment_index", -1)))
        out = tmp_path / f"seg_{len(segment_indices)}.mp4"
        out.write_bytes(b"v")
        return {
            "output_path": str(out),
            "wall_seconds": 1.0,
            "comfyui_url": "http://127.0.0.1:8188",
            "event_id": "ev",
        }

    def fake_tail(source, dest, **_k):
        tail_extracts.append(Path(source))
        Path(dest).write_bytes(b"tail")

    def fake_discard(source, dest, *, discard_frames):
        discard_calls.append((Path(source), Path(dest), discard_frames))
        Path(dest).write_bytes(b"trimmed")
        return Path(dest)

    monkeypatch.setattr(segment_run, "resolve_comfy_output_path", lambda p: Path(str(p)))
    monkeypatch.setattr(segment_run, "extract_tail_clip", fake_tail)
    monkeypatch.setattr(segment_run, "discard_trailing_frames", fake_discard)
    monkeypatch.setattr(segment_run.comfy_client, "generate_for_candidate_with_workflow", fake_gen)

    summary = segment_run.run_segment_batch(
        profile="spark",
        candidate_id="wan22_14b",
        execution_mode="chain",
        base_prompt="chain test",
        target_duration_s=8,
        segment_duration_s=4,
        stitch=False,
    )
    assert summary["totals"]["ok"] == 2
    assert segment_indices == [0, 1]
    assert len(tail_extracts) == 1
    # Segment 0 is trimmed before segment 1's tail extract; both segments trimmed.
    assert len(discard_calls) == 2
    assert all(d[2] == 6 for d in discard_calls)
    assert tail_extracts[0] == discard_calls[0][1]
    assert summary["segments"][0]["output_path"].endswith("_trimmed.mp4")
    assert summary["segments"][1]["output_path"].endswith("_trimmed.mp4")


def test_segment_run_concurrent_skips_color_tail_trim(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(segment_run, "_projects_root", lambda: tmp_path)
    monkeypatch.setattr(segment_run.comfy_client, "ping", lambda *a, **k: True)
    wf = repo_root() / "workflows/wan22/ti2v_5b_smoke.json"
    monkeypatch.setattr(segment_run, "workflow_path_for_candidate", lambda _cid: wf)
    discard_calls: list[int] = []

    def fake_gen(*_a, **_k):
        return {
            "output_path": "video/seg_test.mp4",
            "wall_seconds": 2.0,
            "comfyui_url": "http://127.0.0.1:8188",
            "event_id": "ev-seg",
        }

    def fake_discard(*_a, **_k):
        discard_calls.append(1)
        raise AssertionError("concurrent mode must not trim color tails")

    monkeypatch.setattr(
        segment_run,
        "resolve_comfy_output_path",
        lambda rel: tmp_path / "video" / "seg_test.mp4",
    )
    monkeypatch.setattr(segment_run, "discard_trailing_frames", fake_discard)
    monkeypatch.setattr(segment_run.comfy_client, "generate_for_candidate_with_workflow", fake_gen)
    clip = tmp_path / "video" / "seg_test.mp4"
    clip.parent.mkdir(parents=True, exist_ok=True)
    clip.write_bytes(b"v")

    summary = segment_run.run_segment_batch(
        profile="spark",
        candidate_id="wan22_14b",
        execution_mode="concurrent",
        base_prompt="test shot",
        target_duration_s=8,
        segment_duration_s=4,
        stitch=False,
    )
    assert summary["totals"]["ok"] == 2
    assert discard_calls == []


def test_segment_run_endpoint() -> None:
    from fastapi.testclient import TestClient

    from workbench.app import app

    client = TestClient(app)
    with patch("workbench.app.segment_run.run_segment_batch") as mock_run:
        mock_run.return_value = {"totals": {"attempted": 1, "ok": 1}, "project_id": "p1"}
        resp = client.post(
            "/api/film/segment-run",
            json={
                "profile": "spark",
                "candidate_id": "wan22_14b",
                "base_prompt": "A neon market.",
                "execution_mode": "concurrent",
                "segment_duration_s": 4,
                "target_duration_s": 12,
                "async_job": False,
            },
        )
    assert resp.status_code == 200
    assert resp.json()["status"] == "completed"


def test_concurrent_partial_range_does_not_create_job() -> None:
    from fastapi.testclient import TestClient

    from workbench.app import app

    client = TestClient(app)
    with patch("workbench.app.jobs.create_job") as mock_job:
        resp = client.post(
            "/api/film/segment-run",
            json={
                "profile": "spark",
                "candidate_id": "wan22_14b",
                "base_prompt": "A neon market.",
                "execution_mode": "concurrent",
                "segment_duration_s": 4,
                "target_duration_s": 12,
                "end_segment_index": 0,
                "async_job": False,
            },
        )
    assert resp.status_code == 400
    assert "chain" in resp.json()["detail"]
    mock_job.assert_not_called()


def test_omitted_segment_range_is_full_run() -> None:
    from fastapi.testclient import TestClient

    from workbench.app import app

    client = TestClient(app)
    with patch("workbench.app.segment_run.run_segment_batch") as mock_run:
        mock_run.return_value = {"totals": {"attempted": 1, "ok": 1}, "project_id": "p1"}
        resp = client.post(
            "/api/film/segment-run",
            json={
                "profile": "spark",
                "candidate_id": "wan22_14b",
                "base_prompt": "A neon market.",
                "execution_mode": "concurrent",
                "segment_duration_s": 4,
                "target_duration_s": 12,
                "async_job": False,
            },
        )
    assert resp.status_code == 200
    assert mock_run.call_args.kwargs["start_segment_index"] == 0
    assert mock_run.call_args.kwargs["end_segment_index"] is None


def test_stitch_paths_resolve_relative_and_missing_key(tmp_path: Path, monkeypatch) -> None:
    real = tmp_path / "seg_000.mp4"
    real.write_bytes(b"v")

    def resolve(raw):
        if raw == "video/seg_000.mp4":
            return real
        return None

    monkeypatch.setattr(segment_run, "resolve_comfy_output_path", resolve)
    paths, missing = segment_run.collect_segment_stitch_paths(
        [
            {"index": 0, "ok": True, "output_path": "video/seg_000.mp4"},
            {"index": 1, "ok": True},
        ]
    )
    assert paths == [real]
    assert any("1" in item for item in missing)
