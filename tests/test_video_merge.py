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
