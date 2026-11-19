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

    def fake_discard(source, dest, *, discard_frames):
        Path(dest).write_bytes(b"trimmed")
        return Path(dest)

    monkeypatch.setattr(segment_run, "extract_tail_clip", fake_tail)
    monkeypatch.setattr(segment_run, "discard_trailing_frames", fake_discard)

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


def _resume_manifest(**overrides: object) -> dict:
    manifest: dict = {
        "project_id": "pip-story",
        "profile": "spark",
        "candidate_id": "wan22_14b",
        "segment_count": 5,
        "segments": [
            {"index": i, "ok": True, "output_path": f"/tmp/seg_{i}.mp4"} for i in range(5)
        ],
    }
    manifest.update(overrides)
    return manifest


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        (
            {"start_segment_index": 3, "end_segment_index": 1},
            "start_segment_index",
        ),
        (
            {"start_segment_index": 0, "end_segment_index": 5, "segment_count": 5},
            "segment_count",
        ),
        (
            {
                "start_segment_index": 1,
                "end_segment_index": 1,
                "existing_manifest": None,
            },
            "existing project",
        ),
        (
            {
                "segment_count": 5,
                "end_segment_index": 4,
                "existing_manifest": _resume_manifest(segment_count=4),
            },
            "segment_count must match",
        ),
        (
            {"profile": "5070"},
            "profile",
        ),
        (
            {"candidate_id": "other"},
            "candidate_id",
        ),
        (
            {
                "start_segment_index": 2,
                "end_segment_index": 2,
                "existing_manifest": _resume_manifest(
                    segments=[
                        {"index": 0, "ok": True, "output_path": "/tmp/a.mp4"},
                        {"index": 1, "ok": False, "output_path": None},
                        {"index": 2, "ok": True, "output_path": "/tmp/c.mp4"},
                        {"index": 3, "ok": True, "output_path": "/tmp/d.mp4"},
                        {"index": 4, "ok": True, "output_path": "/tmp/e.mp4"},
                    ]
                ),
            },
            "reference segment",
        ),
        (
            {
                "start_segment_index": 0,
                "end_segment_index": 0,
                "segment_count": 3,
                "preserve_after_end": True,
                "existing_manifest": _resume_manifest(
                    segment_count=3,
                    segments=[
                        {"index": 0, "ok": True, "output_path": "/tmp/a.mp4"},
                        {"index": 1, "ok": False, "output_path": None},
                        {"index": 2, "ok": True, "output_path": "/tmp/c.mp4"},
                    ],
                ),
            },
            "cannot preserve",
        ),
    ],
)
def test_validate_resume_rejects_branch(overrides: dict, message: str) -> None:
    kwargs = {
        "execution_mode": "chain",
        "start_segment_index": 0,
        "end_segment_index": 4,
        "segment_count": 5,
        "preserve_after_end": True,
        "existing_manifest": _resume_manifest(),
        "profile": "spark",
        "candidate_id": "wan22_14b",
    }
    kwargs.update(overrides)
    with pytest.raises(SegmentResumeError, match=message):
        validate_resume_params(**kwargs)


def test_validate_project_id_slug_rejects_dotdot() -> None:
    from film_pipeline.segment_manifest import validate_project_id_slug

    with pytest.raises(SegmentResumeError):
        validate_project_id_slug("..")
    validate_project_id_slug("pip-story")


def test_load_manifest_and_get_reject_dotdot(monkeypatch, tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from film_pipeline import segment_manifest
    from film_pipeline.segment_manifest import load_manifest
    from workbench.app import app

    secret = "SECRET_PARENT_MANIFEST_DO_NOT_LEAK"
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "manifest.json").write_text(
        json.dumps({"secret": secret, "project_id": "escaped", "segments": []}),
        encoding="utf-8",
    )
    monkeypatch.setattr(segment_manifest, "projects_root", lambda: projects)
    with pytest.raises(SegmentResumeError):
        load_manifest("..")

    # httpx collapses a raw ".." segment before the app sees it. Call ASGI with that path.
    import asyncio

    messages: list[dict] = []
    path = "/api/film/segment-projects/.."

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    asyncio.run(
        app(
            {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": path,
                "raw_path": path.encode(),
                "query_string": b"",
                "headers": [(b"host", b"test")],
                "client": ("127.0.0.1", 123),
                "server": ("test", 80),
            },
            receive,
            send,
        )
    )
    status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    assert status == 400
    assert secret not in body.decode()
    encoded = TestClient(app).get("/api/film/segment-projects/%2E%2E")
    assert encoded.status_code == 400
    assert secret not in encoded.text


def test_failed_retry_keeps_prior_clip(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(segment_run, "_projects_root", lambda: tmp_path)
    monkeypatch.setattr(segment_run.comfy_client, "ping", lambda *a, **k: True)
    wf = repo_root() / "workflows/wan22/ti2v_5b_smoke.json"
    monkeypatch.setattr(segment_run, "workflow_path_for_candidate", lambda _cid: wf)
    monkeypatch.setattr(segment_run, "chain_i2v_workflow_path_for_profile", lambda _p: wf)
    def fake_tail(_src, dest, **_k):
        Path(dest).write_bytes(b"t")

    def fake_discard(source, dest, *, discard_frames):
        Path(dest).write_bytes(b"trimmed")
        return Path(dest)

    monkeypatch.setattr(segment_run, "extract_tail_clip", fake_tail)
    monkeypatch.setattr(segment_run, "discard_trailing_frames", fake_discard)

    pid = "retry-keep"
    project_dir = tmp_path / pid
    project_dir.mkdir()
    prev = tmp_path / "prev.mp4"
    prev.write_bytes(b"v")
    manifest = {
        "project_id": pid,
        "profile": "spark",
        "candidate_id": "wan22_14b",
        "segment_count": 2,
        "segments": [
            {"index": 0, "ok": True, "output_path": str(prev)},
            {"index": 1, "ok": True, "output_path": str(prev)},
        ],
    }
    (project_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def boom(*_a, **_k):
        raise RuntimeError("retry exploded")

    monkeypatch.setattr(segment_run.comfy_client, "generate_for_candidate_with_workflow", boom)
    summary = segment_run.run_segment_batch(
        profile="spark",
        candidate_id="wan22_14b",
        execution_mode="chain",
        base_prompt="test",
        target_duration_s=8,
        segment_duration_s=4,
        project_id=pid,
        stitch=False,
        start_segment_index=1,
        end_segment_index=1,
    )
    segment = summary["segments"][1]
    assert segment["ok"] is True
    assert segment["output_path"] == str(prev)
    assert segment["retry_failed"] is True
    assert "retry exploded" in segment["retry_error"]


def test_resume_trims_stored_reference_and_kept_stitch_clips(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(segment_run, "_projects_root", lambda: tmp_path)
    monkeypatch.setattr(segment_run.comfy_client, "ping", lambda *a, **k: True)
    wf = repo_root() / "workflows/wan22/ti2v_5b_smoke.json"
    monkeypatch.setattr(segment_run, "workflow_path_for_candidate", lambda _cid: wf)
    monkeypatch.setattr(segment_run, "chain_i2v_workflow_path_for_profile", lambda _p: wf)

    pid = "resume-trim"
    project_dir = tmp_path / pid
    project_dir.mkdir()
    raw0 = tmp_path / "raw0.mp4"
    raw2 = tmp_path / "raw2.mp4"
    already = tmp_path / "seg_009_trimmed.mp4"
    raw0.write_bytes(b"v")
    raw2.write_bytes(b"v")
    already.write_bytes(b"v")
    manifest = {
        "project_id": pid,
        "profile": "spark",
        "candidate_id": "wan22_14b",
        "segment_count": 3,
        "segments": [
            {"index": 0, "ok": True, "output_path": str(raw0)},
            {"index": 1, "ok": False, "output_path": None},
            {
                "index": 2,
                "ok": True,
                "output_path": str(raw2),
                "chain_tail_discard_frames": 0,
            },
        ],
    }
    (project_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    new_clip = tmp_path / "new.mp4"
    discard_sources: list[Path] = []
    tail_sources: list[Path] = []
    stitched: list[list[Path]] = []

    def fake_gen(*_a, **_k):
        new_clip.write_bytes(b"v")
        return {
            "output_path": str(new_clip),
            "wall_seconds": 1.0,
            "comfyui_url": "http://127.0.0.1:8188",
            "event_id": "ev",
            "history": {},
        }

    def fake_discard(source, dest, *, discard_frames):
        discard_sources.append(Path(source))
        Path(dest).write_bytes(b"trimmed")
        assert discard_frames == 6
        return Path(dest)

    def fake_tail(source, dest, **_k):
        tail_sources.append(Path(source))
        Path(dest).write_bytes(b"tail")

    monkeypatch.setattr(segment_run, "resolve_comfy_output_path", lambda p: Path(str(p)))
    monkeypatch.setattr(segment_run.comfy_client, "generate_for_candidate_with_workflow", fake_gen)
    monkeypatch.setattr(segment_run, "discard_trailing_frames", fake_discard)
    monkeypatch.setattr(segment_run, "extract_tail_clip", fake_tail)
    monkeypatch.setattr(
        segment_run,
        "stitch_segments",
        lambda paths, _master: stitched.append(list(paths)),
    )

    summary = segment_run.run_segment_batch(
        profile="spark",
        candidate_id="wan22_14b",
        execution_mode="chain",
        base_prompt="test",
        target_duration_s=12,
        segment_duration_s=4,
        project_id=pid,
        stitch=True,
        start_segment_index=1,
        end_segment_index=1,
    )
    assert summary["stitched"] is True
    assert tail_sources == [project_dir / "segments" / "000" / "seg_000_trimmed.mp4"]
    assert raw0 in discard_sources
    assert raw2 in discard_sources
    assert new_clip in discard_sources
    assert discard_sources.count(raw0) == 1
    assert all(path.name.endswith("_trimmed.mp4") for path in stitched[0])
    assert summary["segments"][0]["output_path"].endswith("seg_000_trimmed.mp4")
    assert summary["segments"][2]["output_path"].endswith("seg_002_trimmed.mp4")


def test_resume_skips_trim_when_reference_already_trimmed(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(segment_run, "_projects_root", lambda: tmp_path)
    monkeypatch.setattr(segment_run.comfy_client, "ping", lambda *a, **k: True)
    wf = repo_root() / "workflows/wan22/ti2v_5b_smoke.json"
    monkeypatch.setattr(segment_run, "workflow_path_for_candidate", lambda _cid: wf)
    monkeypatch.setattr(segment_run, "chain_i2v_workflow_path_for_profile", lambda _p: wf)

    pid = "resume-already"
    project_dir = tmp_path / pid
    project_dir.mkdir()
    trimmed = project_dir / "seg_000_trimmed.mp4"
    counted = tmp_path / "counted.mp4"
    trimmed.write_bytes(b"v")
    counted.write_bytes(b"v")
    manifest = {
        "project_id": pid,
        "profile": "spark",
        "candidate_id": "wan22_14b",
        "segment_count": 3,
        "segments": [
            {"index": 0, "ok": True, "output_path": str(trimmed)},
            {"index": 1, "ok": False, "output_path": None},
            {
                "index": 2,
                "ok": True,
                "output_path": str(counted),
                "chain_tail_discard_frames": 6,
            },
        ],
    }
    (project_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    new_clip = tmp_path / "new.mp4"
    discard_sources: list[Path] = []
    tail_sources: list[Path] = []

    def fake_gen(*_a, **_k):
        new_clip.write_bytes(b"v")
        return {
            "output_path": str(new_clip),
            "wall_seconds": 1.0,
            "comfyui_url": "http://127.0.0.1:8188",
            "event_id": "ev",
            "history": {},
        }

    def fake_discard(source, dest, *, discard_frames):
        discard_sources.append(Path(source))
        Path(dest).write_bytes(b"trimmed")
        return Path(dest)

    def fake_tail(source, dest, **_k):
        tail_sources.append(Path(source))
        Path(dest).write_bytes(b"tail")

    monkeypatch.setattr(segment_run, "resolve_comfy_output_path", lambda p: Path(str(p)))
    monkeypatch.setattr(segment_run.comfy_client, "generate_for_candidate_with_workflow", fake_gen)
    monkeypatch.setattr(segment_run, "discard_trailing_frames", fake_discard)
    monkeypatch.setattr(segment_run, "extract_tail_clip", fake_tail)

    summary = segment_run.run_segment_batch(
        profile="spark",
        candidate_id="wan22_14b",
        execution_mode="chain",
        base_prompt="test",
        target_duration_s=12,
        segment_duration_s=4,
        project_id=pid,
        stitch=True,
        start_segment_index=1,
        end_segment_index=1,
    )
    assert tail_sources == [trimmed]
    assert trimmed not in discard_sources
    assert counted not in discard_sources
    assert discard_sources == [new_clip]
    assert summary["segments"][0]["output_path"] == str(trimmed)
    assert summary["segments"][2]["output_path"] == str(counted)


def test_project_dir_rejects_dotdot(tmp_path: Path, monkeypatch) -> None:
    from film_pipeline.agent import session_store

    monkeypatch.setattr(session_store, "_projects_root", lambda: tmp_path)
    with pytest.raises(FileNotFoundError):
        session_store._project_dir("..")
    with pytest.raises(FileNotFoundError):
        session_store._project_dir("")
    with pytest.raises(FileNotFoundError):
        session_store._project_dir("a/b")
    project_id = "123e4567-e89b-12d3-a456-426614174000"
    assert session_store._project_dir(project_id) == tmp_path / project_id
