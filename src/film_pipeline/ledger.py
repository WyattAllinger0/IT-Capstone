from __future__ import annotations

import json
import socket
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from film_pipeline.settings import get_settings, repo_root


def _spool_dirs() -> tuple[Path, Path]:
    base = repo_root() / "data" / "spool"
    pending = base / "pending"
    ack = base / "ack"
    pending.mkdir(parents=True, exist_ok=True)
    ack.mkdir(parents=True, exist_ok=True)
    return pending, ack


def _write_pending(event_id: str, payload: dict[str, Any]) -> Path:
    pending, _ = _spool_dirs()
    path = pending / f"{event_id}.json"
    tmp = pending / f"{event_id}.json.tmp"
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)
    return path


def _ack_pending(event_id: str) -> None:
    pending, ack = _spool_dirs()
    src = pending / f"{event_id}.json"
    if src.exists():
        dst = ack / f"{event_id}.json"
        src.replace(dst)


def _post_event(payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    settings = get_settings()
    url = settings.events_store_url.rstrip("/") + "/v1/events"
    headers = {"X-API-Key": settings.events_api_key}
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(url, json=payload, headers=headers)
        body: dict[str, Any] = {}
        try:
            body = resp.json()
        except Exception:
            body = {"raw": resp.text}
        return resp.status_code, body


PDF_METADATA_KEYS = (
    "condition",
    "scene_id",
    "attempt",
    "prompting_variant",
    "model_candidate",
)


def _pdf_metadata(**fields: Any) -> dict[str, Any]:
    return {k: fields[k] for k in PDF_METADATA_KEYS if k in fields and fields[k] is not None}


def emit_model_comparison(
    *,
    candidate_id: str,
    host_profile: str | None = None,
    tier: str | None = None,
    gpu_seconds: float | None = None,
    wall_seconds: float | None = None,
    vram_peak_mb: float | None = None,
    outcome: str = "ok",
    extra: dict[str, Any] | None = None,
    **fields: Any,
) -> dict[str, Any]:
    meta = _pdf_metadata(**fields)
    merged_extra: dict[str, Any] = dict(extra or {})
    merged_extra.update(meta)
    merged_extra.setdefault("model_candidate", candidate_id)
    merged_extra.update({k: v for k, v in fields.items() if k not in PDF_METADATA_KEYS})
    return emit(
        "model_comparison",
        host_profile=host_profile,
        tier=tier,
        model=candidate_id,
        gpu_seconds=gpu_seconds,
        wall_seconds=wall_seconds,
        vram_peak_mb=vram_peak_mb,
        outcome=outcome,
        extra=merged_extra,
    )


def emit_video_gen(
    *,
    tier: str,
    host_profile: str | None = None,
    model: str | None = None,
    gpu_seconds: float | None = None,
    wall_seconds: float | None = None,
    outcome: str = "ok",
    extra: dict[str, Any] | None = None,
    **fields: Any,
) -> dict[str, Any]:
    meta = _pdf_metadata(**fields)
    merged_extra: dict[str, Any] = dict(extra or {})
    merged_extra.update(meta)
    merged_extra.update({k: v for k, v in fields.items() if k not in PDF_METADATA_KEYS})
    return emit(
        "video_gen",
        host_profile=host_profile,
        tier=tier,
        model=model or tier,
        gpu_seconds=gpu_seconds,
        wall_seconds=wall_seconds,
        outcome=outcome,
        extra=merged_extra,
    )


def emit_human_effort(
    *,
    host_profile: str | None = None,
    effort_minutes: float,
    task: str,
    outcome: str = "ok",
    extra: dict[str, Any] | None = None,
    **fields: Any,
) -> dict[str, Any]:
    meta = _pdf_metadata(**fields)
    merged_extra: dict[str, Any] = dict(extra or {})
    merged_extra.update(meta)
    merged_extra["effort_minutes"] = effort_minutes
    merged_extra["task"] = task
    merged_extra.update({k: v for k, v in fields.items() if k not in PDF_METADATA_KEYS})
    return emit(
        "human_effort",
        host_profile=host_profile,
        outcome=outcome,
        extra=merged_extra,
    )


def emit_llm_call(
    *,
    host_profile: str | None = None,
    model: str | None = None,
    purpose: str | None = None,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    total_tokens: int | None = None,
    outcome: str = "ok",
    extra: dict[str, Any] | None = None,
    **fields: Any,
) -> dict[str, Any]:
    meta = _pdf_metadata(**fields)
    merged_extra: dict[str, Any] = dict(extra or {})
    merged_extra.update(meta)
    merged_extra.update({k: v for k, v in fields.items() if k not in PDF_METADATA_KEYS})
    return emit(
        "llm_call",
        host_profile=host_profile,
        model=model,
        purpose=purpose,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        outcome=outcome,
        extra=merged_extra,
    )


def emit(
    event_type: str,
    *,
    host_profile: str | None = None,
    tier: str | None = None,
    event_id: str | None = None,
    **fields: Any,
) -> dict[str, Any]:
    """Spool-first emit; POST to central store; ACK on 201 or 200 duplicate."""
    settings = get_settings()
    eid = event_id or str(uuid.uuid4())
    payload: dict[str, Any] = {
        "event_id": eid,
        "event_type": event_type,
        "client_timestamp": datetime.now(timezone.utc).isoformat(),
        "host_profile": host_profile or settings.film_stack_profile,
        "hostname": socket.gethostname(),
        **fields,
    }
    if tier is not None:
        payload["tier"] = tier
    _write_pending(eid, payload)
    try:
        status, body = _post_event(payload)
    except (httpx.HTTPError, OSError) as exc:
        payload["emit_error"] = str(exc)
        return {"event_id": eid, "stored": False, "spool": "pending", "error": str(exc)}
    except Exception as exc:
        payload["emit_error"] = str(exc)
        return {"event_id": eid, "stored": False, "spool": "pending", "error": str(exc)}

    if status == 201 or (status == 200 and body.get("status") == "duplicate"):
        _ack_pending(eid)
        return {"event_id": eid, "stored": True, "http_status": status, "body": body}
    payload["emit_error"] = f"HTTP {status}: {body}"
    return {"event_id": eid, "stored": False, "spool": "pending", "http_status": status, "body": body}


def sync_pending() -> tuple[int, int]:
    """Returns (synced_count, remaining_pending)."""
    pending, _ = _spool_dirs()
    synced = 0
    for path in sorted(pending.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        eid = payload.get("event_id") or path.stem
        try:
            status, body = _post_event(payload)
        except (httpx.HTTPError, OSError, Exception):
            continue
        if status == 201 or (status == 200 and body.get("status") == "duplicate"):
            _ack_pending(eid)
            synced += 1
    remaining = len(list(pending.glob("*.json")))
    return synced, remaining
