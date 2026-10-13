from __future__ import annotations

import json
import logging
import socket
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypeVar

from film_pipeline.kulla_config import framework_installed, kulla_root, load_kulla_yaml
from film_pipeline.settings import get_settings

logger = logging.getLogger(__name__)

T = TypeVar("T")


def _ledger_dir() -> Path:
    d = kulla_root() / "ledger"
    d.mkdir(parents=True, exist_ok=True)
    return d


def append_worklog(
    *,
    purpose: str,
    status: str,
    detail: dict[str, Any] | None = None,
) -> str:
    """Append a JSON line to kulla/ledger/workbench-sessions.jsonl (substrate audit trail)."""
    settings = get_settings()
    cfg = load_kulla_yaml()
    entry_id = str(uuid.uuid4())
    record = {
        "entry_id": entry_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "purpose": purpose,
        "status": status,
        "agent_id": cfg.get("agent_id") or "workbench-planner",
        "project_id": cfg.get("project_id") or settings.kulla_project_id or "",
        "host_profile": settings.film_stack_profile,
        "hostname": socket.gethostname(),
        "detail": detail or {},
    }
    path = _ledger_dir() / "workbench-sessions.jsonl"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return entry_id


def _require_substrate() -> None:
    if not framework_installed():
        raise RuntimeError(
            "KULLA_ENABLED=true but kulla/framework is missing. "
            "Run ./scripts/install-kulla-framework.sh from the repo root."
        )


def run_planner_session(operation: Callable[[], T], *, purpose: str = "plan") -> T:
    """
    Wrap planner/LLM work. When KULLA_ENABLED=true, log to kulla/ledger and require
    installed framework substrate. Token/compute rollups stay in ledger.emit (events API).
    """
    settings = get_settings()
    if not settings.kulla_enabled:
        return operation()

    _require_substrate()
    entry_id = append_worklog(purpose=purpose, status="started")
    try:
        result = operation()
    except Exception as exc:
        append_worklog(
            purpose=purpose,
            status="error",
            detail={"entry_id": entry_id, "error": str(exc)},
        )
        raise
    append_worklog(
        purpose=purpose,
        status="completed",
        detail={"entry_id": entry_id, "result_type": type(result).__name__},
    )
    logger.info("Kulla workbench session %s completed (%s)", entry_id, purpose)
    return result
