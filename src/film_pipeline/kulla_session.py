from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TypeVar

from film_pipeline.settings import get_settings

logger = logging.getLogger(__name__)

T = TypeVar("T")


def run_planner_session(operation: Callable[[], T], *, purpose: str = "plan") -> T:
    """
    Wrap planner/LLM work. When KULLA_ENABLED=true, substrate hooks go here (deferred).
    Events are emitted by callers via ledger.emit — not duplicated here.
    """
    settings = get_settings()
    if settings.kulla_enabled:
        logger.info("Kulla substrate enabled but not wired yet; running planner directly (%s)", purpose)
        # Future: pull_context, brokered_inquiry, worklog, brokered_write rollups
    return operation()
