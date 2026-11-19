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


def tail_frame_window(
    total_frames: int,
    *,
    keep_frames: int,
    discard_frames: int = 0,
) -> tuple[int, int]:
    """Return inclusive (start, end) frame indices for the usable tail.

    When discard_frames > 0, the last discard_frames of the source are skipped
    before selecting keep_frames. Indices are 0-based inclusive.
    """
    if keep_frames < 1:
        raise ValueError("keep_frames must be >= 1")
    if discard_frames < 0:
        raise ValueError("discard_frames must be >= 0")
    if total_frames < 1:
        raise ValueError("total_frames must be >= 1")

    usable_end = total_frames - 1 - discard_frames
    if usable_end < 0:
        raise TailExtractError(
            f"Segment has {total_frames} frames; discard_frames={discard_frames} leaves nothing"
        )
    start = max(0, usable_end - keep_frames + 1)
    return start, usable_end


def extract_tail_clip(
    source: Path,
    dest: Path,
    *,
    tail_frame_count: int,
    allow_short: bool = False,
) -> None:
    """Extract the last tail_frame_count frames into dest (frame-accurate, no B-frames).

    Source is expected to already have any color-tail frames discarded by the
    caller; this function does not discard again.
    """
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
    start, end = tail_frame_window(
        total_frames,
        keep_frames=min(tail_frame_count, total_frames),
        discard_frames=0,
    )
    expected = end - start + 1

    result = _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(source),
            "-vf",
            f"select=between(n\\,{start}\\,{end}),setpts=N/FRAME_RATE/TB",
            "-frames:v",
            str(expected),
            "-c:v",
            "libx264",
            "-bf",
            "0",
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(dest),
        ],
        timeout_s=180.0,
    )
    if result.returncode != 0:
        raise TailExtractError(f"ffmpeg tail extract failed: {result.stderr or result.stdout}")

    out_frames = probe_video_frame_count(dest)
    if out_frames < expected and not allow_short:
        raise TailExtractError(
            f"Tail clip has {out_frames} frames; expected {expected}"
        )


def discard_trailing_frames(
    source: Path,
    dest: Path,
    *,
    discard_frames: int,
) -> Path:
    """Write source with the last discard_frames removed.

    If discard_frames is 0, returns source unchanged (dest is not written).
    """
    if discard_frames < 0:
        raise ValueError("discard_frames must be >= 0")
    if discard_frames == 0:
        return source
    if not source.is_file():
        raise TailExtractError(f"Source clip missing: {source}")

    total_frames = probe_video_frame_count(source)
    if total_frames <= discard_frames:
        raise TailExtractError(
            f"Segment has {total_frames} frames; cannot discard {discard_frames}"
        )
    end = total_frames - 1 - discard_frames
    expected = end + 1
    dest.parent.mkdir(parents=True, exist_ok=True)

    result = _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(source),
            "-vf",
            f"select=between(n\\,0\\,{end}),setpts=N/FRAME_RATE/TB",
            "-frames:v",
            str(expected),
            "-c:v",
            "libx264",
            "-bf",
            "0",
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(dest),
        ],
        timeout_s=180.0,
    )
    if result.returncode != 0:
        raise TailExtractError(
            f"ffmpeg trailing-frame discard failed: {result.stderr or result.stdout}"
        )

    out_frames = probe_video_frame_count(dest)
    if out_frames < expected:
        raise TailExtractError(
            f"Trimmed clip has {out_frames} frames; expected {expected}"
        )
    return dest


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
