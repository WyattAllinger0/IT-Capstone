from __future__ import annotations

from pathlib import Path

import pytest

from film_pipeline.video_merge import MergePathError, concat_videos, resolve_clip_path


def test_resolve_clip_path_rejects_traversal(tmp_path: Path, monkeypatch) -> None:
    from film_pipeline import video_merge

    monkeypatch.setattr(video_merge, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(
        video_merge,
        "projects_root",
        lambda: tmp_path / "data" / "film-projects",
    )
    with pytest.raises(MergePathError):
        resolve_clip_path("../outside.mp4")


def test_concat_videos_missing_file(tmp_path: Path) -> None:
    a = tmp_path / "a.mp4"
    a.write_bytes(b"x")
    missing = tmp_path / "b.mp4"
    with pytest.raises(FileNotFoundError, match="missing"):
        concat_videos([a, missing], tmp_path / "out.mp4")


def test_resolve_clip_path_rejects_outside_root_and_accepts_inside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from film_pipeline import video_merge

    class _Settings:
        comfy_output_dir = ""

    monkeypatch.setattr(video_merge, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(video_merge, "projects_root", lambda: tmp_path / "data" / "film-projects")
    monkeypatch.setattr(video_merge, "get_settings", lambda: _Settings())
    outside = tmp_path.parent / "outside-merge" / "clip.mp4"
    outside.parent.mkdir(parents=True, exist_ok=True)
    outside.write_bytes(b"nope")
    assert ".." not in str(outside)
    with pytest.raises(MergePathError):
        resolve_clip_path(str(outside))
    inside = tmp_path / "inside.mp4"
    inside.write_bytes(b"ok")
    assert resolve_clip_path(str(inside)) == inside.resolve()


def test_concat_list_quotes_apostrophe_and_is_not_shared(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    quoted = tmp_path / "it's.mp4"
    other = tmp_path / "b.mp4"
    quoted.write_bytes(b"a")
    other.write_bytes(b"b")
    seen: dict[str, str] = {}

    def fake_run(args, **_kwargs):
        list_path = Path(args[args.index("-i") + 1])
        seen["name"] = list_path.name
        seen["text"] = list_path.read_text(encoding="utf-8")

        class _Result:
            returncode = 1
            stderr = "ffmpeg missing"
            stdout = ""

        return _Result()

    monkeypatch.setattr("film_pipeline.video_merge.subprocess.run", fake_run)
    with pytest.raises(RuntimeError, match="ffmpeg"):
        concat_videos([quoted, other], tmp_path / "out.mp4")
    assert seen["name"] != "concat_list.txt"
    assert seen["name"].endswith(".concat.txt")
    assert not (tmp_path / "concat_list.txt").exists()
    assert list(tmp_path.glob("*.concat.txt")) == []
    line = seen["text"].splitlines()[0]
    assert line.startswith("file '")
    assert line.endswith("'")
    assert "'\\''" in line


def test_merge_api_rejects_bad_names_and_missing_ffmpeg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from film_pipeline import video_merge
    from workbench.app import app

    client = TestClient(app)
    monkeypatch.setattr("film_pipeline.frames.ffmpeg_available", lambda: True)
    bad_parent = client.post(
        "/api/film/merge",
        json={"clips": ["a.mp4", "b.mp4"], "output_name": "../x.mp4"},
    )
    assert bad_parent.status_code == 400
    bad_slash = client.post(
        "/api/film/merge",
        json={"clips": ["a.mp4", "b.mp4"], "output_name": "foo/bar.mp4"},
    )
    assert bad_slash.status_code == 400
    too_many = client.post(
        "/api/film/merge",
        json={"clips": [f"c{i}.mp4" for i in range(65)], "output_name": "cut.mp4"},
    )
    assert too_many.status_code in (400, 422)
    assert too_many.status_code != 200

    monkeypatch.setattr(video_merge, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(video_merge, "projects_root", lambda: tmp_path / "data" / "film-projects")
    clip_a = tmp_path / "a.mp4"
    clip_b = tmp_path / "b.mp4"
    clip_a.write_bytes(b"a")
    clip_b.write_bytes(b"b")
    monkeypatch.setattr("film_pipeline.frames.ffmpeg_available", lambda: False)
    missing_ffmpeg = client.post(
        "/api/film/merge",
        json={"clips": [str(clip_a), str(clip_b)], "output_name": "cut.mp4"},
    )
    assert missing_ffmpeg.status_code == 503
