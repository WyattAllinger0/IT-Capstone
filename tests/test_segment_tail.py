from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from film_pipeline.segment_tail import (
    TailExtractError,
    discard_trailing_frames,
    extract_tail_clip,
    tail_frame_window,
)


def test_tail_frame_window_keep_24_discard_6() -> None:
    start, end = tail_frame_window(100, keep_frames=24, discard_frames=6)
    assert (start, end) == (70, 93)


def test_tail_frame_window_no_discard() -> None:
    start, end = tail_frame_window(100, keep_frames=24, discard_frames=0)
    assert (start, end) == (76, 99)


def test_tail_frame_window_discard_exhausts() -> None:
    with pytest.raises(TailExtractError):
        tail_frame_window(5, keep_frames=24, discard_frames=6)


def test_extract_tail_clip_uses_frame_select_and_no_bframes(monkeypatch, tmp_path: Path) -> None:
    source = tmp_path / "seg.mp4"
    dest = tmp_path / "tail_24f.mp4"
    source.write_bytes(b"fake")
    cmds: list[list[str]] = []

    monkeypatch.setattr(
        "film_pipeline.segment_tail.probe_video_frame_count",
        lambda path: 96 if path == source else 24,
    )

    def fake_run(cmd, *, timeout_s=120.0):
        cmds.append(cmd)
        dest.write_bytes(b"out")
        return MagicMock(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("film_pipeline.segment_tail._run", fake_run)

    extract_tail_clip(source, dest, tail_frame_count=24)

    assert len(cmds) == 1
    cmd = cmds[0]
    assert "ffmpeg" in cmd[0]
    vf = cmd[cmd.index("-vf") + 1]
    assert "select=between(n\\,72\\,95)" in vf
    assert "-bf" in cmd
    assert cmd[cmd.index("-bf") + 1] == "0"
    assert cmd[cmd.index("-frames:v") + 1] == "24"


def test_discard_trailing_frames_zero_returns_source(tmp_path: Path) -> None:
    source = tmp_path / "seg.mp4"
    source.write_bytes(b"v")
    dest = tmp_path / "trimmed.mp4"
    assert discard_trailing_frames(source, dest, discard_frames=0) == source
    assert not dest.exists()


def test_discard_trailing_frames_writes_trimmed(monkeypatch, tmp_path: Path) -> None:
    source = tmp_path / "seg.mp4"
    dest = tmp_path / "trimmed.mp4"
    source.write_bytes(b"fake")
    cmds: list[list[str]] = []

    monkeypatch.setattr(
        "film_pipeline.segment_tail.probe_video_frame_count",
        lambda path: 96 if path == source else 90,
    )

    def fake_run(cmd, *, timeout_s=120.0):
        cmds.append(cmd)
        dest.write_bytes(b"out")
        return MagicMock(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("film_pipeline.segment_tail._run", fake_run)

    out = discard_trailing_frames(source, dest, discard_frames=6)
    assert out == dest
    cmd = cmds[0]
    vf = cmd[cmd.index("-vf") + 1]
    assert "select=between(n\\,0\\,89)" in vf
    assert cmd[cmd.index("-bf") + 1] == "0"
    assert cmd[cmd.index("-frames:v") + 1] == "90"
