from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

from film_pipeline.comfy_client import resolve_comfy_output_path
from film_pipeline.segment_manifest import projects_root
from film_pipeline.settings import get_settings, repo_root


class MergePathError(ValueError):
    """Clip path is missing or outside allowed roots."""


def _allowed_roots() -> list[Path]:
    settings = get_settings()
    roots = [repo_root().resolve(), projects_root().resolve()]
    comfy = (settings.comfy_output_dir or "").strip()
    if comfy:
        roots.append(Path(comfy).expanduser().resolve())
    return roots


def resolve_clip_path(raw: str) -> Path:
    text = raw.strip()
    if not text or ".." in text:
        raise MergePathError(f"invalid clip path: {raw!r}")
    candidate = Path(text).expanduser()
    if not candidate.is_absolute():
        candidate = (repo_root() / candidate).resolve()
    else:
        candidate = candidate.resolve()
    if not candidate.is_file():
        alt = resolve_comfy_output_path(text)
        if alt is not None and alt.is_file():
            candidate = alt.resolve()
        else:
            raise MergePathError(f"clip not found: {raw!r}")
    allowed = _allowed_roots()
    if not any(candidate == root or root in candidate.parents for root in allowed):
        raise MergePathError(f"clip path outside allowed directories: {candidate}")
    return candidate


def merge_clips(clip_paths: list[str], output_path: Path) -> dict[str, object]:
    if len(clip_paths) < 2:
        raise ValueError("at least two clips required")
    resolved = [resolve_clip_path(p) for p in clip_paths]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    concat_videos(resolved, output_path)
    return {
        "output_path": str(output_path.resolve()),
        "clip_count": len(resolved),
        "clips": [str(p) for p in resolved],
    }


def _concat_line(path: Path) -> str:
    text = str(path.resolve()).replace("'", "'\\''")
    return f"file '{text}'"


def concat_videos(segment_paths: list[Path], output_path: Path) -> None:
    """Concatenate video files in order using ffmpeg concat demuxer (-c copy)."""
    if not segment_paths:
        raise ValueError("No clips to concatenate")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    missing = [str(p) for p in segment_paths if not p.is_file()]
    if missing:
        raise FileNotFoundError(f"Clip files missing for concat: {missing}")
    list_file = output_path.with_name(f".{output_path.stem}.{uuid.uuid4().hex}.concat.txt")
    try:
        lines = [_concat_line(p) for p in segment_paths]
        list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        result = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c",
                "copy",
                str(output_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg concat failed: {result.stderr or result.stdout}")
    finally:
        list_file.unlink(missing_ok=True)
