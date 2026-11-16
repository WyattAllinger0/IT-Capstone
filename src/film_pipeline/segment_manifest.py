from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from film_pipeline.comfy_client import resolve_comfy_output_path
from film_pipeline.settings import get_settings, repo_root


class SegmentResumeError(ValueError):
    """Invalid resume parameters or manifest state."""


def projects_root() -> Path:
    settings = get_settings()
    root = Path(settings.film_projects_dir)
    if not root.is_absolute():
        root = repo_root() / root
    return root


def manifest_path(project_id: str) -> Path:
    return projects_root() / project_id / "manifest.json"


def load_manifest(project_id: str) -> dict[str, Any]:
    validate_project_id_slug(project_id)
    path = manifest_path(project_id)
    if not path.is_file():
        raise FileNotFoundError(f"Unknown segment project: {project_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def list_segment_projects() -> list[dict[str, Any]]:
    root = projects_root()
    if not root.is_dir():
        return []
    summaries: list[dict[str, Any]] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        mpath = child / "manifest.json"
        if not mpath.is_file():
            continue
        if (child / "project.json").is_file() and not mpath.is_file():
            continue
        try:
            data = json.loads(mpath.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        segments = data.get("segments") or []
        ok_count = sum(1 for s in segments if isinstance(s, dict) and s.get("ok"))
        seg_count = int(data.get("segment_count") or len(segments) or 0)
        updated = mpath.stat().st_mtime
        summaries.append(
            {
                "project_id": data.get("project_id") or child.name,
                "display_name": data.get("display_name"),
                "ok_count": ok_count,
                "segment_count": seg_count,
                "execution_mode": data.get("execution_mode"),
                "updated_at": datetime.fromtimestamp(updated, tz=timezone.utc).isoformat(),
            }
        )
    summaries.sort(key=lambda s: s.get("updated_at") or "", reverse=True)
    return summaries


def _segment_row(manifest: dict[str, Any], index: int) -> dict[str, Any] | None:
    segments = manifest.get("segments") or []
    for s in segments:
        if isinstance(s, dict) and int(s.get("index", -1)) == index:
            return s
    if index < len(segments) and isinstance(segments[index], dict):
        return segments[index]
    return None


def manifest_segment_summary(manifest: dict[str, Any]) -> dict[str, Any]:
    count = int(manifest.get("segment_count") or 0)
    rows: list[dict[str, Any]] = []
    ok_count = 0
    next_suggested = 0
    for i in range(count):
        row = _segment_row(manifest, i) or {"index": i, "ok": False}
        ok = bool(row.get("ok"))
        if ok:
            ok_count += 1
        else:
            if i == next_suggested and not ok:
                next_suggested = i
            elif i > next_suggested and ok_count == i:
                pass
        comfy_error = row.get("comfy_error")
        error = row.get("error")
        if not error and isinstance(comfy_error, str):
            error = comfy_error
        rows.append(
            {
                "index": i,
                "shot_number": i + 1,
                "ok": ok,
                "output_path": row.get("output_path"),
                "comfy_status": row.get("comfy_status"),
                "error": error,
                "comfy_error": comfy_error,
            }
        )
    for i, row in enumerate(rows):
        if not row["ok"]:
            next_suggested = i
            break
    else:
        next_suggested = count if count else 0

    return {
        "ok_count": ok_count,
        "segment_count": count,
        "next_suggested_start": next_suggested,
        "segments": rows,
    }


def validate_resume_params(
    *,
    execution_mode: str,
    start_segment_index: int,
    end_segment_index: int,
    segment_count: int,
    preserve_after_end: bool,
    existing_manifest: dict[str, Any] | None,
    profile: str,
    candidate_id: str,
) -> None:
    if start_segment_index < 0 or end_segment_index < 0:
        raise SegmentResumeError("segment indices must be non-negative")
    if start_segment_index > end_segment_index:
        raise SegmentResumeError("start_segment_index must be <= end_segment_index")
    if end_segment_index >= segment_count:
        raise SegmentResumeError(
            f"end_segment_index {end_segment_index} must be < segment_count {segment_count}"
        )

    if start_segment_index > 0 or end_segment_index < segment_count - 1:
        if execution_mode != "chain":
            raise SegmentResumeError("resume requires execution_mode chain")

    if existing_manifest is None:
        if start_segment_index > 0:
            raise SegmentResumeError("start_segment_index > 0 requires an existing project_id")
        return

    if int(existing_manifest.get("segment_count") or 0) != segment_count:
        raise SegmentResumeError(
            "segment_count must match the existing manifest (change target_duration to match)"
        )
    if existing_manifest.get("profile") != profile:
        raise SegmentResumeError(
            f"profile {profile!r} does not match manifest profile {existing_manifest.get('profile')!r}"
        )
    if existing_manifest.get("candidate_id") != candidate_id:
        raise SegmentResumeError(
            f"candidate_id {candidate_id!r} does not match manifest "
            f"{existing_manifest.get('candidate_id')!r}"
        )

    if execution_mode == "chain" and start_segment_index > 0:
        ref = resolve_reference_segment(existing_manifest, start_segment_index)
        if ref is None:
            raise SegmentResumeError(
                f"reference segment {start_segment_index - 1} is missing or not ok"
            )

    if preserve_after_end and end_segment_index < segment_count - 1:
        for i in range(end_segment_index + 1, segment_count):
            row = _segment_row(existing_manifest, i)
            if row is None or not row.get("ok"):
                raise SegmentResumeError(
                    f"cannot preserve segment {i}: not ok in manifest (regenerate or fix first)"
                )


def seed_segment_results(manifest: dict[str, Any], count: int) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = [{} for _ in range(count)]
    for i in range(count):
        row = _segment_row(manifest, i)
        if row:
            results[i] = dict(row)
    return results


def resolve_reference_segment(
    manifest: dict[str, Any], start_index: int
) -> dict[str, Any] | None:
    if start_index <= 0:
        return None
    row = _segment_row(manifest, start_index - 1)
    if not row or not row.get("ok") or not row.get("output_path"):
        return None
    path = resolve_comfy_output_path(str(row["output_path"]))
    if path is None or not path.is_file():
        return None
    return row


def archive_segment_outputs(seg_dir: Path) -> None:
    """Move current segment MP4 and comfy_history into archive/<timestamp>/."""
    if not seg_dir.is_dir():
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archive = seg_dir / "archive" / stamp
    archive.mkdir(parents=True, exist_ok=True)
    for name in ("comfy_history.json",):
        src = seg_dir / name
        if src.is_file():
            shutil.move(str(src), str(archive / name))
    for pattern in ("*.mp4",):
        for src in seg_dir.glob(pattern):
            if src.parent == seg_dir:
                shutil.move(str(src), str(archive / src.name))


def continuity_warnings(
    *,
    start: int,
    end: int,
    segment_count: int,
    preserve_after_end: bool,
) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []
    if preserve_after_end and end < segment_count - 1:
        warnings.append(
            {
                "between": [end, end + 1],
                "type": "preserved_tail_not_rechained",
            }
        )
    return warnings


_SLUG_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$")


def validate_project_id_slug(project_id: str) -> None:
    if not _SLUG_RE.match(project_id) or ".." in project_id:
        raise SegmentResumeError(f"invalid project_id slug: {project_id!r}")
