from __future__ import annotations

import json
import subprocess
from pathlib import Path


class TailExtractError(RuntimeError):
    pass


def _run(cmd: list[str], *, timeout_s: float = 120.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout_s,
        check=False,
    )


def probe_video_frame_count(path: Path) -> int:
    result = _run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-count_frames",
            "-show_entries",
            "stream=nb_read_frames,r_frame_rate,avg_frame_rate",
            "-of",
            "json",
            str(path),
        ],
        timeout_s=60.0,
    )
    if result.returncode != 0:
        raise TailExtractError(f"ffprobe failed for {path}: {result.stderr or result.stdout}")
    data = json.loads(result.stdout or "{}")
    streams = data.get("streams") or []
    if not streams:
        raise TailExtractError(f"No video stream in {path}")
    stream = streams[0]
    frames_raw = stream.get("nb_read_frames")
    if frames_raw is not None and str(frames_raw).isdigit():
        return int(frames_raw)
    # Fallback: duration × fps estimate via nb_frames if present
    nb = stream.get("nb_frames")
    if nb is not None and str(nb).isdigit():
        return int(nb)
    raise TailExtractError(f"Could not determine frame count for {path}")


def extract_tail_clip(
    source: Path,
    dest: Path,
    *,
    tail_frame_count: int,
    fps: float = 24.0,
    allow_short: bool = False,
) -> None:
    """Extract the last tail_frame_count frames (or ~1s) into dest."""
    if tail_frame_count < 1:
        raise ValueError("tail_frame_count must be >= 1")
    if not source.is_file():
        raise TailExtractError(f"Source clip missing: {source}")
    dest.parent.mkdir(parents=True, exist_ok=True)

    total_frames = probe_video_frame_count(source)
    if total_frames < tail_frame_count and not allow_short:
        raise TailExtractError(
            f"Segment has {total_frames} frames; need at least {tail_frame_count} for chain tail"
        )
    start_frame = max(0, total_frames - tail_frame_count)
    start_s = start_frame / fps if fps > 0 else 0.0

    result = _run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start_s:.6f}",
            "-i",
            str(source),
            "-frames:v",
            str(tail_frame_count),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(dest),
        ],
        timeout_s=180.0,
    )
    if result.returncode != 0:
        raise TailExtractError(f"ffmpeg tail extract failed: {result.stderr or result.stdout}")

    out_frames = probe_video_frame_count(dest)
    if out_frames < tail_frame_count and not allow_short:
        raise TailExtractError(
            f"Tail clip has {out_frames} frames; expected {tail_frame_count}"
        )


def extract_last_frame_png(source: Path, dest: Path) -> None:
    if not source.is_file():
        raise TailExtractError(f"Source clip missing: {source}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    result = _run(
        [
            "ffmpeg",
            "-y",
            "-sseof",
            "-0.04",
            "-i",
            str(source),
            "-frames:v",
            "1",
            str(dest),
        ],
        timeout_s=60.0,
    )
    if result.returncode != 0:
        raise TailExtractError(f"ffmpeg last-frame extract failed: {result.stderr or result.stdout}")
