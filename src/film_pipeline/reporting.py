from __future__ import annotations

import csv
import io
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

import yaml

from film_pipeline.settings import repo_root

RUBRIC_CSV = "data/eval/rubric-scores.csv"
RUBRIC_SUPPRESSIONS = "data/eval/rubric-suppressions.json"
RUBRIC_EVENT = "rubric_score"
HUMAN_EFFORT_EVENT = "human_effort"

CHART_IDS = frozenset(
    {
        "rubric_by_iteration",
        "agentic_vs_direct",
        "quality_cost_per_minute",
    }
)


def _load_yaml(path: Path) -> Any:
    if not path.is_file():
        return None
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def _config_dir(config_dir: Path | None = None) -> Path:
    return config_dir or repo_root() / "config"


def load_rubric_config(config_dir: Path | None = None) -> dict[str, Any]:
    data = _load_yaml(_config_dir(config_dir) / "rubric.yaml") or {}
    return {
        "scale": data.get("scale") or {"min": 1, "max": 5},
        "dimensions": list(data.get("dimensions") or []),
    }


def load_commercial_rates(config_dir: Path | None = None) -> dict[str, Any]:
    data = _load_yaml(_config_dir(config_dir) / "commercial-rates.yaml") or {}
    return {
        "currency": data.get("currency", "USD"),
        "default_clip_seconds": float(data.get("default_clip_seconds") or 15),
        "gpu_usd_per_hour": dict(data.get("gpu_usd_per_hour") or {}),
        "default_gpu_usd_per_hour": float(data.get("default_gpu_usd_per_hour") or 0.5),
    }


def _proposal_paths(config_dir: Path | None = None) -> list[Path]:
    root = repo_root()
    paths: list[Path] = []
    prop_dir = _config_dir(config_dir) / "proposal"
    if prop_dir.is_dir():
        paths.extend(sorted(prop_dir.glob("*.yaml")))
    docs_prop = root / "docs" / "proposal"
    if docs_prop.is_dir():
        paths.extend(sorted(docs_prop.glob("*.yaml")))
    return paths


def load_proposal_tables(config_dir: Path | None = None) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for path in _proposal_paths(config_dir):
        data = _load_yaml(path)
        if isinstance(data, dict):
            merged.update(data)
    if not merged:
        merged["table_1"] = {
            "title": "Table 1",
            "columns": [],
            "rows": [],
            "note": "Add config/proposal/*.yaml or docs/proposal/*.yaml",
        }
    return merged


def rubric_csv_path(root: Path | None = None) -> Path:
    return (root or repo_root()) / RUBRIC_CSV


def rubric_suppressions_path(root: Path | None = None) -> Path:
    return (root or repo_root()) / RUBRIC_SUPPRESSIONS


def _reviewer_suppression_key(comparison_event_id: str, reviewer_name: str) -> tuple[str, str]:
    return (comparison_event_id.strip(), reviewer_name.strip().casefold())


def load_rubric_suppressions(path: Path | None = None) -> set[tuple[str, str]]:
    p = path or rubric_suppressions_path()
    if not p.is_file():
        return set()
    try:
        import json

        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    out: set[tuple[str, str]] = set()
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        cid = str(entry.get("comparison_event_id") or "").strip()
        rev = str(entry.get("reviewer_name") or "").strip()
        if cid and rev:
            out.add(_reviewer_suppression_key(cid, rev))
    return out


def save_rubric_suppressions(keys: set[tuple[str, str]], path: Path | None = None) -> None:
    import json

    p = path or rubric_suppressions_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = [
        {"comparison_event_id": cid, "reviewer_name": rev}
        for cid, rev in sorted(keys)
    ]
    p.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def add_rubric_suppression(
    comparison_event_id: str,
    reviewer_name: str,
    path: Path | None = None,
) -> None:
    keys = load_rubric_suppressions(path)
    keys.add(_reviewer_suppression_key(comparison_event_id, reviewer_name))
    save_rubric_suppressions(keys, path=path)


def _row_suppressed(row: dict[str, Any], suppressions: set[tuple[str, str]]) -> bool:
    cid = str(row.get("comparison_event_id") or "").strip()
    rev = str(row.get("reviewer_name") or "").strip()
    if not cid or not rev:
        return False
    return _reviewer_suppression_key(cid, rev) in suppressions


def read_rubric_rows(path: Path | None = None) -> list[dict[str, str]]:
    p = path or rubric_csv_path()
    if not p.is_file():
        return []
    with p.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


RUBRIC_CSV_FIELDS = [
    "recorded_at",
    "scene_id",
    "comparison_event_id",
    "reviewer_name",
    "iteration",
    "dimension",
    "score",
    "condition",
    "host_profile",
    "notes",
    "event_id",
]


def import_rubric_csv(text: str, path: Path | None = None) -> dict[str, int]:
    """Parse external-viewer CSV (header row required) and append rows."""
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("CSV must include a header row")
    appended = 0
    skipped = 0
    for raw in reader:
        if not any(str(v or "").strip() for v in raw.values()):
            skipped += 1
            continue
        row = {k: (raw.get(k) or "").strip() for k in RUBRIC_CSV_FIELDS}
        if not row.get("scene_id") or not row.get("dimension"):
            skipped += 1
            continue
        try:
            row["score"] = float(row.get("score") or 0)
        except ValueError:
            skipped += 1
            continue
        if not row.get("recorded_at"):
            from datetime import datetime, timezone

            row["recorded_at"] = datetime.now(timezone.utc).isoformat()
        append_rubric_row(row, path=path)
        appended += 1
    return {"appended": appended, "skipped": skipped}


def append_rubric_row(row: dict[str, Any], path: Path | None = None) -> None:
    p = path or rubric_csv_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    write_header = not p.is_file() or p.stat().st_size == 0
    with p.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=RUBRIC_CSV_FIELDS, extrasaction="ignore")
        if write_header:
            writer.writeheader()
        writer.writerow({k: row.get(k, "") for k in RUBRIC_CSV_FIELDS})


def _rubric_row_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("comparison_event_id") or "").strip(),
        str(row.get("reviewer_name") or "").strip().casefold(),
        str(row.get("dimension") or "").strip(),
    )


def write_rubric_rows(rows: list[dict[str, Any]], path: Path | None = None) -> None:
    p = path or rubric_csv_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=RUBRIC_CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in RUBRIC_CSV_FIELDS})


def upsert_rubric_row(row: dict[str, Any], path: Path | None = None) -> None:
    """Replace CSV row matching comparison_event_id + reviewer_name + dimension."""
    p = path or rubric_csv_path()
    key = _rubric_row_key(row)
    kept: list[dict[str, str]] = []
    for existing in read_rubric_rows(p):
        if _rubric_row_key(existing) != key:
            kept.append(existing)
    normalized = {k: row.get(k, "") for k in RUBRIC_CSV_FIELDS}
    kept.append({k: str(normalized.get(k) or "") for k in RUBRIC_CSV_FIELDS})
    write_rubric_rows(kept, path=p)


def delete_rubric_for_reviewer(
    *,
    comparison_event_id: str,
    reviewer_name: str,
    path: Path | None = None,
) -> int:
    """Remove all rubric rows for a reviewer on a comparison clip. Returns rows removed."""
    p = path or rubric_csv_path()
    cid = comparison_event_id.strip()
    reviewer_cf = reviewer_name.strip().casefold()
    kept: list[dict[str, str]] = []
    removed = 0
    for existing in read_rubric_rows(p):
        if (
            str(existing.get("comparison_event_id") or "").strip() == cid
            and str(existing.get("reviewer_name") or "").strip().casefold() == reviewer_cf
        ):
            removed += 1
            continue
        kept.append(existing)
    write_rubric_rows(kept, path=p)
    add_rubric_suppression(comparison_event_id, reviewer_name)
    return removed


def list_rubric_reviewers(
    comparison_event_id: str,
    *,
    events: list[dict[str, Any]] | None = None,
    csv_path: Path | None = None,
) -> list[str]:
    cid = comparison_event_id.strip()
    suppressions = load_rubric_suppressions()
    names: set[str] = set()
    if events:
        for e in events:
            if e.get("event_type") != RUBRIC_EVENT:
                continue
            if str(_event_field(e, "comparison_event_id") or "").strip() != cid:
                continue
            name = str(_event_field(e, "reviewer_name") or "").strip()
            if not name:
                continue
            if _reviewer_suppression_key(cid, name) in suppressions:
                continue
            names.add(name)
    for row in read_rubric_rows(csv_path):
        if str(row.get("comparison_event_id") or "").strip() != cid:
            continue
        name = str(row.get("reviewer_name") or "").strip()
        if not name:
            continue
        if _reviewer_suppression_key(cid, name) in suppressions:
            continue
        names.add(name)
    return sorted(names, key=str.casefold)


def rubric_scores_for_reviewer(
    *,
    comparison_event_id: str,
    reviewer_name: str,
    events: list[dict[str, Any]] | None = None,
    csv_path: Path | None = None,
) -> dict[str, float]:
    """Latest score per dimension for one reviewer on one comparison event."""
    cid = comparison_event_id.strip()
    reviewer_cf = reviewer_name.strip().casefold()
    if _reviewer_suppression_key(cid, reviewer_name) in load_rubric_suppressions():
        return {}
    by_dim: dict[str, float] = {}
    if events:
        for e in events:
            if e.get("event_type") != RUBRIC_EVENT:
                continue
            if str(_event_field(e, "comparison_event_id") or "").strip() != cid:
                continue
            if str(_event_field(e, "reviewer_name") or "").strip().casefold() != reviewer_cf:
                continue
            dim = str(_event_field(e, "dimension") or "").strip()
            if not dim:
                continue
            try:
                by_dim[dim] = float(_event_field(e, "score") or 0)
            except (TypeError, ValueError):
                continue
    for row in read_rubric_rows(csv_path):
        if str(row.get("comparison_event_id") or "").strip() != cid:
            continue
        if str(row.get("reviewer_name") or "").strip().casefold() != reviewer_cf:
            continue
        dim = str(row.get("dimension") or "").strip()
        if not dim:
            continue
        try:
            by_dim[dim] = float(row.get("score") or 0)
        except (TypeError, ValueError):
            continue
    return by_dim


def _dedupe_rubric_logical_key(row: dict[str, Any]) -> tuple[Any, ...]:
    cid = str(row.get("comparison_event_id") or "").strip()
    rev = str(row.get("reviewer_name") or "").strip().casefold()
    dim = str(row.get("dimension") or "").strip()
    if cid and rev and dim:
        return ("clip", cid, rev, dim)
    if cid and dim:
        return ("clip_norev", cid, dim)
    eid = str(row.get("event_id") or "").strip()
    if eid:
        return ("event", eid)
    return (
        "legacy",
        str(row.get("scene_id") or ""),
        str(row.get("iteration") or ""),
        dim,
    )


def _dedupe_rubric_logical_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep last row per logical rubric identity (clip reviewer dimension, else event id)."""
    order: list[tuple[Any, ...]] = []
    by_key: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        key = _dedupe_rubric_logical_key(row)
        if key not in by_key:
            order.append(key)
        enriched = dict(row)
        enriched.setdefault("reviewer_name", "")
        by_key[key] = enriched
    return [by_key[k] for k in order]


def _event_field(event: dict[str, Any], key: str) -> Any:
    extra = event.get("extra")
    if isinstance(extra, dict) and key in extra:
        return extra.get(key)
    return event.get(key)


def _normalize_events(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [dict(e) for e in events]


def _rubric_scores_from_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for e in events:
        if e.get("event_type") != RUBRIC_EVENT:
            continue
        rows.append(
            {
                "iteration": int(_event_field(e, "iteration") or 1),
                "dimension": str(_event_field(e, "dimension") or ""),
                "score": float(_event_field(e, "score") or 0),
                "scene_id": _event_field(e, "scene_id"),
                "comparison_event_id": _event_field(e, "comparison_event_id"),
                "reviewer_name": str(_event_field(e, "reviewer_name") or ""),
                "event_id": e.get("event_id"),
            }
        )
    return rows


def _combined_rubric_rows(
    events: list[dict[str, Any]],
    csv_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Merge events then CSV (CSV wins on same logical key). Honor reviewer suppressions after delete."""
    suppressions = load_rubric_suppressions()
    order: list[tuple[Any, ...]] = []
    by_key: dict[tuple[Any, ...], dict[str, Any]] = {}

    def _merge_row(row: dict[str, Any]) -> None:
        if _row_suppressed(row, suppressions):
            return
        key = _dedupe_rubric_logical_key(row)
        if key not in by_key:
            order.append(key)
        by_key[key] = row

    for ev_row in _rubric_scores_from_events(events):
        _merge_row(ev_row)
    for row in read_rubric_rows(csv_path):
        eid = str(row.get("event_id") or "").strip()
        try:
            _merge_row(
                {
                    "iteration": int(row.get("iteration") or 1),
                    "dimension": row.get("dimension") or "",
                    "score": float(row.get("score") or 0),
                    "scene_id": row.get("scene_id"),
                    "comparison_event_id": row.get("comparison_event_id") or "",
                    "reviewer_name": str(row.get("reviewer_name") or ""),
                    "event_id": eid or None,
                }
            )
        except (TypeError, ValueError):
            continue
    return [by_key[k] for k in order]


def series_rubric_by_iteration(
    events: list[dict[str, Any]],
    *,
    csv_path: Path | None = None,
) -> dict[str, Any]:
    rows = _combined_rubric_rows(events, csv_path)
    if not rows:
        return {
            "chart": "rubric_by_iteration",
            "empty": True,
            "message": "No rubric scores yet. POST /api/rubric or add data/eval/rubric-scores.csv.",
            "labels": [],
            "datasets": [],
        }
    by_iter: dict[int, list[float]] = defaultdict(list)
    for r in rows:
        by_iter[int(r["iteration"])].append(float(r["score"]))
    labels = [str(i) for i in sorted(by_iter)]
    values = [round(sum(by_iter[i]) / len(by_iter[i]), 3) for i in sorted(by_iter)]
    return {
        "chart": "rubric_by_iteration",
        "empty": False,
        "labels": labels,
        "datasets": [{"label": "Mean rubric score", "data": values}],
    }


def series_agentic_vs_direct(events: list[dict[str, Any]]) -> dict[str, Any]:
    agentic_gpu = 0.0
    direct_gpu = 0.0
    agentic_count = 0
    direct_count = 0
    for e in events:
        if e.get("event_type") != "video_gen":
            continue
        gpu = float(e.get("gpu_seconds") or 0)
        cond = str(_event_field(e, "condition") or "").lower()
        purpose = str(_event_field(e, "purpose") or "").lower()
        is_agentic = purpose == "plan" or "agent" in cond or cond.startswith("agentic")
        if is_agentic:
            agentic_gpu += gpu
            agentic_count += 1
        else:
            direct_gpu += gpu
            direct_count += 1
    if agentic_count == 0 and direct_count == 0:
        return {
            "chart": "agentic_vs_direct",
            "empty": True,
            "message": "No video_gen events yet.",
            "labels": ["Agentic", "Direct"],
            "datasets": [],
        }
    return {
        "chart": "agentic_vs_direct",
        "empty": False,
        "labels": ["Agentic", "Direct"],
        "datasets": [
            {
                "label": "GPU seconds",
                "data": [round(agentic_gpu, 2), round(direct_gpu, 2)],
            },
            {
                "label": "Run count",
                "data": [agentic_count, direct_count],
            },
        ],
    }


def _gpu_cost_usd(gpu_seconds: float, host_profile: str | None, rates: dict[str, Any]) -> float:
    per_hour = rates["gpu_usd_per_hour"].get(host_profile or "")
    if per_hour is None:
        per_hour = rates["default_gpu_usd_per_hour"]
    return gpu_seconds / 3600.0 * float(per_hour)


def series_quality_cost_per_minute(
    events: list[dict[str, Any]],
    *,
    csv_path: Path | None = None,
    config_dir: Path | None = None,
) -> dict[str, Any]:
    rates = load_commercial_rates(config_dir)
    clip_sec = rates["default_clip_seconds"]
    rubric_rows = _combined_rubric_rows(events, csv_path)
    mean_quality = None
    if rubric_rows:
        mean_quality = sum(r["score"] for r in rubric_rows) / len(rubric_rows)

    total_cost = 0.0
    total_gpu = 0.0
    for e in events:
        if e.get("event_type") == "video_gen":
            gpu = float(e.get("gpu_seconds") or 0)
            total_gpu += gpu
            total_cost += _gpu_cost_usd(gpu, e.get("host_profile"), rates)
        elif e.get("event_type") == "llm_call":
            # Token cost not modeled; negligible vs GPU for capstone charts
            pass

    clip_minutes = clip_sec / 60.0
    if total_gpu <= 0 and mean_quality is None:
        return {
            "chart": "quality_cost_per_minute",
            "empty": True,
            "message": "Need video_gen GPU time and/or rubric scores.",
            "labels": [],
            "datasets": [],
        }

    cost_per_min = round(total_cost / clip_minutes, 4) if clip_minutes else 0.0
    labels = ["Est. cost / clip-min", "Mean rubric (1–5)"]
    data = [cost_per_min, round(mean_quality, 3) if mean_quality is not None else 0.0]
    return {
        "chart": "quality_cost_per_minute",
        "empty": False,
        "labels": labels,
        "datasets": [{"label": "Quality vs cost proxy", "data": data}],
        "meta": {
            "currency": rates["currency"],
            "assumed_clip_seconds": clip_sec,
            "total_gpu_seconds": round(total_gpu, 2),
            "total_estimated_cost": round(total_cost, 4),
        },
    }


def build_series(
    chart: str,
    events: Iterable[dict[str, Any]],
    *,
    csv_path: Path | None = None,
    config_dir: Path | None = None,
) -> dict[str, Any]:
    if chart not in CHART_IDS:
        raise ValueError(f"Unknown chart: {chart}")
    ev = _normalize_events(events)
    if chart == "rubric_by_iteration":
        return series_rubric_by_iteration(ev, csv_path=csv_path)
    if chart == "agentic_vs_direct":
        return series_agentic_vs_direct(ev)
    return series_quality_cost_per_minute(ev, csv_path=csv_path, config_dir=config_dir)


def export_report_csv(
    events: Iterable[dict[str, Any]],
    *,
    csv_path: Path | None = None,
) -> str:
    """Combined rubric rows + summary video_gen lines for download."""
    ev = _normalize_events(events)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["section", "key", "value"])
    for r in read_rubric_rows(csv_path):
        writer.writerow(["rubric", r.get("scene_id", ""), r.get("score", "")])
    for e in ev:
        if e.get("event_type") == "video_gen":
            writer.writerow(
                [
                    "video_gen",
                    _event_field(e, "scene_id") or e.get("event_id", ""),
                    e.get("gpu_seconds", ""),
                ]
            )
        elif e.get("event_type") == HUMAN_EFFORT_EVENT:
            extra = e.get("extra") if isinstance(e.get("extra"), dict) else {}
            minutes = e.get("effort_minutes") or extra.get("effort_minutes") or ""
            writer.writerow(
                [
                    "human_effort",
                    _event_field(e, "scene_id") or e.get("event_id", ""),
                    minutes,
                ]
            )
    return buf.getvalue()
