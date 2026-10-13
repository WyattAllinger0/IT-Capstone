from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from film_pipeline.settings import get_settings


def ffmpeg_available() -> bool:
    settings = get_settings()
    if not settings.ffmpeg_enabled:
        return False
    return shutil.which("ffmpeg") is not None


def extract_keyframes(
    video_path: str | Path,
    *,
    count: int = 3,
    work_dir: Path | None = None,
) -> tuple[list[Path], dict[str, Any]]:
    """Extract PNG frames via ffmpeg. Returns ([], meta) when skipped."""
    path = Path(video_path)
    meta: dict[str, Any] = {"ffmpeg": False, "reason": None}
    if not path.is_file():
        meta["reason"] = f"clip not found: {path}"
        return [], meta
    if not ffmpeg_available():
        meta["reason"] = "ffmpeg disabled or not installed"
        return [], meta

    out_dir = work_dir or Path(tempfile.mkdtemp(prefix="film-frames-"))
    out_dir.mkdir(parents=True, exist_ok=True)
    pattern = str(out_dir / "frame_%03d.png")
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(path),
        "-vf",
        f"select=not(mod(n\\,{max(1, count)}))",
        "-frames:v",
        str(count),
        pattern,
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
    except (subprocess.CalledProcessError, subprocess.TimeoutError, OSError) as exc:
        meta["reason"] = str(exc)
        return [], meta

    frames = sorted(out_dir.glob("frame_*.png"))
    meta["ffmpeg"] = True
    meta["frame_count"] = len(frames)
    return frames, meta
