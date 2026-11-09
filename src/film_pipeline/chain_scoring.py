from __future__ import annotations

import csv
import io
import statistics
from datetime import datetime, timezone
from typing import Any

from film_pipeline import reporting
from film_pipeline.segment_manifest import load_manifest, manifest_segment_summary

CHAIN_CONDITION = "chain_production"
ACCEPTANCE_MIN = 3.0

WIDE_CSV_HEADERS = [
    "project_id",
    "shot_number",
    "segment_index",
    "reviewer_name",
    "narrative",
    "visual",
    "motion",
    "prompt_fidelity",
    "production_ready",
    "notes",
]


def scene_id_for_segment(project_id: str, index: int) -> str:
    return f"{project_id}::seg_{index:03d}"


def comparison_event_id_for_segment(project_id: str, index: int) -> str:
    return f"chain:{project_id}:seg_{index:03d}"


def dimension_ids() -> list[str]:
    cfg = reporting.load_rubric_config()
    return [str(d["id"]) for d in cfg.get("dimensions") or [] if d.get("id")]


def segment_acceptance(scores: dict[str, float], min_score: float = ACCEPTANCE_MIN) -> bool:
    dims = dimension_ids()
    if len(dims) < 1:
        return False
    for dim in dims:
        val = scores.get(dim)
        if val is None or float(val) < min_score:
            return False
    return True


def _scores_for_segment(
    project_id: str,
    index: int,
    reviewer_name: str,
) -> dict[str, float]:
    cid = comparison_event_id_for_segment(project_id, index)
    return reporting.rubric_scores_for_reviewer(
        comparison_event_id=cid,
        reviewer_name=reviewer_name,
    )


def _notes_for_segment(project_id: str, index: int, reviewer_name: str) -> str:
    cid = comparison_event_id_for_segment(project_id, index)
    reviewer_cf = reviewer_name.strip().casefold()
    for row in reporting.read_rubric_rows():
        if str(row.get("comparison_event_id") or "").strip() != cid:
            continue
        if str(row.get("reviewer_name") or "").strip().casefold() != reviewer_cf:
            continue
        note = str(row.get("notes") or "").strip()
        if note:
            return note
    return ""


def _list_reviewers_for_project(project_id: str) -> list[str]:
    prefix = f"chain:{project_id}:seg_"
    found: set[str] = set()
    for row in reporting.read_rubric_rows():
        cid = str(row.get("comparison_event_id") or "").strip()
        if not cid.startswith(prefix):
            continue
        rev = str(row.get("reviewer_name") or "").strip()
        if rev:
            found.add(rev)
    return sorted(found, key=str.casefold)


def build_chain_results(
    project_id: str,
    *,
    reviewer_name: str | None = None,
) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    summary = manifest_segment_summary(manifest)
    count = int(manifest.get("segment_count") or 0)
    reviewers = [reviewer_name.strip()] if reviewer_name and reviewer_name.strip() else _list_reviewers_for_project(project_id)

    segments_out: list[dict[str, Any]] = []
    for i in range(count):
        row = None
        for s in summary.get("segments") or []:
            if int(s.get("index", -1)) == i:
                row = s
                break
        ok = bool(row and row.get("ok"))
        output_path = row.get("output_path") if row else None
        seg_manifest = None
        for s in manifest.get("segments") or []:
            if isinstance(s, dict) and int(s.get("index", -1)) == i:
                seg_manifest = s
                break
        generation_event_id = (seg_manifest or {}).get("generation_event_id") or ""

        by_reviewer: dict[str, dict[str, Any]] = {}
        for rev in reviewers:
            scores = _scores_for_segment(project_id, i, rev)
            mean = statistics.mean(scores.values()) if scores else None
            by_reviewer[rev] = {
                "scores": scores,
                "mean": round(mean, 3) if mean is not None else None,
                "pass": segment_acceptance(scores) if scores else False,
                "notes": _notes_for_segment(project_id, i, rev),
            }

        primary_scores: dict[str, float] = {}
        primary_mean = None
        primary_pass = False
        primary_notes = ""
        if reviewer_name and reviewer_name.strip():
            primary = by_reviewer.get(reviewer_name.strip(), {})
            primary_scores = dict(primary.get("scores") or {})
            primary_mean = primary.get("mean")
            primary_pass = bool(primary.get("pass"))
            primary_notes = str(primary.get("notes") or "")

        segments_out.append(
            {
                "index": i,
                "shot_number": i + 1,
                "ok": ok,
                "output_path": output_path,
                "scene_id": scene_id_for_segment(project_id, i),
                "comparison_event_id": comparison_event_id_for_segment(project_id, i),
                "generation_event_id": generation_event_id,
                "scores": primary_scores,
                "mean": primary_mean,
                "pass": primary_pass,
                "notes": primary_notes,
                "by_reviewer": by_reviewer if not reviewer_name else None,
            }
        )

    return {
        "project_id": project_id,
        "display_name": manifest.get("display_name"),
        "manifest": {
            "segment_count": count,
            "stitched": manifest.get("stitched"),
            "master_path": manifest.get("master_path"),
        },
        "summary": summary,
        "reviewers": reviewers,
        "segments": segments_out,
        "acceptance_min": ACCEPTANCE_MIN,
    }


def rubric_row_dict(
    *,
    project_id: str,
    index: int,
    dimension: str,
    score: float,
    reviewer_name: str,
    host_profile: str,
    notes: str = "",
    generation_event_id: str = "",
) -> dict[str, Any]:
    return {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "scene_id": scene_id_for_segment(project_id, index),
        "comparison_event_id": comparison_event_id_for_segment(project_id, index),
        "reviewer_name": reviewer_name.strip(),
        "iteration": 1,
        "dimension": dimension,
        "score": score,
        "condition": CHAIN_CONDITION,
        "host_profile": host_profile,
        "notes": notes,
        "event_id": generation_event_id,
    }


def _parse_shot_index(raw: dict[str, str], row_num: int) -> int:
    if raw.get("segment_index"):
        return int(raw["segment_index"])
    if raw.get("shot_number"):
        return int(raw["shot_number"]) - 1
    raise ValueError(f"row {row_num}: need shot_number or segment_index")


def import_chain_rubric_wide_csv(
    text: str,
    *,
    project_id: str | None = None,
) -> dict[str, int]:
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("CSV must include a header row")
    dims = dimension_ids()
    saved = 0
    skipped = 0
    for row_num, raw in enumerate(reader, start=2):
        if not any(str(v or "").strip() for v in raw.values()):
            skipped += 1
            continue
        pid = (raw.get("project_id") or "").strip()
        if project_id and pid and pid != project_id:
            skipped += 1
            continue
        if project_id and not pid:
            pid = project_id
        if not pid:
            skipped += 1
            continue
        reviewer = (raw.get("reviewer_name") or "").strip()
        if not reviewer:
            skipped += 1
            continue
        try:
            index = _parse_shot_index({k: (v or "").strip() for k, v in raw.items()}, row_num)
        except (ValueError, TypeError):
            skipped += 1
            continue
        notes = (raw.get("notes") or "").strip()
        from film_pipeline.settings import get_settings

        host = get_settings().film_stack_profile
        row_scores = 0
        for dim in dims:
            raw_score = (raw.get(dim) or "").strip()
            if not raw_score:
                continue
            try:
                score = float(raw_score)
            except ValueError:
                continue
            if score < 1 or score > 5:
                skipped += 1
                continue
            row = rubric_row_dict(
                project_id=pid,
                index=index,
                dimension=dim,
                score=score,
                reviewer_name=reviewer,
                host_profile=host,
                notes=notes,
            )
            reporting.upsert_rubric_row(row)
            row_scores += 1
        if row_scores:
            saved += row_scores
        else:
            skipped += 1
    return {"saved": saved, "skipped": skipped}


def import_chain_rubric_csv(
    text: str,
    *,
    project_id: str | None = None,
) -> dict[str, int]:
    """Wide format if header has narrative/visual; else delegate to long rubric import."""
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("CSV must include a header row")
    names = {n.strip().lower() for n in reader.fieldnames if n}
    if "dimension" in names:
        stats = reporting.import_rubric_csv(text)
        return {"saved": stats.get("appended", 0), "skipped": stats.get("skipped", 0)}
    if "narrative" in names or "visual" in names:
        return import_chain_rubric_wide_csv(text, project_id=project_id)
    raise ValueError("Unrecognized CSV format; use wide or long rubric headers")


def export_chain_rubric_wide_csv(
    project_id: str,
    *,
    reviewer_name: str | None = None,
    include_scores: bool = True,
) -> str:
    manifest = load_manifest(project_id)
    count = int(manifest.get("segment_count") or 0)
    dims = dimension_ids()
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=WIDE_CSV_HEADERS, extrasaction="ignore")
    writer.writeheader()
    for i in range(count):
        ok = False
        for s in manifest.get("segments") or []:
            if isinstance(s, dict) and int(s.get("index", -1)) == i:
                ok = bool(s.get("ok"))
                break
        if not ok:
            continue
        row: dict[str, Any] = {
            "project_id": project_id,
            "shot_number": i + 1,
            "segment_index": i,
            "reviewer_name": reviewer_name or "",
            "notes": "",
        }
        if include_scores and reviewer_name:
            scores = _scores_for_segment(project_id, i, reviewer_name)
            for dim in dims:
                if dim in scores:
                    row[dim] = scores[dim]
            row["notes"] = _notes_for_segment(project_id, i, reviewer_name)
        writer.writerow(row)
    return buf.getvalue()
