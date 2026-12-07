from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

_jobs: dict[str, dict[str, Any]] = {}
_cancel_events: dict[str, threading.Event] = {}
_lock = threading.Lock()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_job(*, kind: str, meta: dict[str, Any] | None = None) -> str:
    job_id = str(uuid.uuid4())
    with _lock:
        _jobs[job_id] = {
            "job_id": job_id,
            "kind": kind,
            "status": "pending",
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
            "meta": dict(meta or {}),
            "result": None,
            "error": None,
            "progress": None,
            "cancel_requested": False,
        }
        _cancel_events[job_id] = threading.Event()
    return job_id


def update_job(job_id: str, **fields: Any) -> None:
    with _lock:
        job = _jobs.get(job_id)
        if not job:
            return
        job.update(fields)
        job["updated_at"] = _now_iso()


def get_job(job_id: str) -> dict[str, Any] | None:
    with _lock:
        job = _jobs.get(job_id)
        return dict(job) if job else None


def cancel_event(job_id: str) -> threading.Event | None:
    with _lock:
        return _cancel_events.get(job_id)


def request_cancel(job_id: str) -> bool:
    """Ask a running job to stop. Returns False when the job is unknown or already done."""
    with _lock:
        job = _jobs.get(job_id)
        if not job:
            return False
        if job["status"] in ("completed", "failed", "stopped"):
            return False
        event = _cancel_events.get(job_id)
        if event is not None:
            event.set()
        job["cancel_requested"] = True
        job["status"] = "stopping"
        job["updated_at"] = _now_iso()
        return True


def cancel_requested(job_id: str) -> bool:
    event = cancel_event(job_id)
    return event is not None and event.is_set()


def run_in_background(job_id: str, fn: Callable[[], dict[str, Any]]) -> None:
    def worker() -> None:
        update_job(job_id, status="running")
        try:
            result = fn()
            status = "stopped" if cancel_requested(job_id) else "completed"
            update_job(job_id, status=status, result=result)
        except Exception as exc:
            update_job(job_id, status="failed", error=str(exc))

    threading.Thread(target=worker, daemon=True).start()
