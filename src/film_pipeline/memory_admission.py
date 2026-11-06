from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass(frozen=True)
class AdmissionConfig:
    memory_budget_gb: float = 128.0
    memory_slush_gb: float = 20.0
    max_pool_util: float = 0.85
    poll_s: float = 2.0

    @property
    def effective_budget_gb(self) -> float:
        return self.memory_budget_gb * self.max_pool_util


class MemoryAdmissionGate:
    """Reserve unified-memory budget before starting a Comfy job (wait-and-hold)."""

    def __init__(
        self,
        config: AdmissionConfig,
        *,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._config = config
        self._sleep = sleep
        self._lock = threading.Lock()
        self._active: dict[str, float] = {}

    def active_reserved_gb(self) -> float:
        with self._lock:
            return sum(self._active.values())

    def _would_fit(self, estimate_gb: float) -> bool:
        """Active job reservations must fit in (budget − slush) × max_pool_util."""
        active = sum(self._active.values()) + estimate_gb
        cap_gb = (
            self._config.memory_budget_gb - self._config.memory_slush_gb
        ) * self._config.max_pool_util
        return active <= cap_gb

    def try_acquire(self, estimate_gb: float) -> Optional[str]:
        if estimate_gb <= 0:
            return str(uuid.uuid4())
        with self._lock:
            if not self._would_fit(estimate_gb):
                return None
            token = str(uuid.uuid4())
            self._active[token] = estimate_gb
            return token

    def acquire(
        self,
        estimate_gb: float,
        *,
        timeout_s: float | None = None,
        cancel_event: threading.Event | None = None,
    ) -> str:
        deadline = None if timeout_s is None else time.time() + timeout_s
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise TimeoutError("Memory admission cancelled")
            token = self.try_acquire(estimate_gb)
            if token is not None:
                return token
            if deadline is not None and time.time() >= deadline:
                raise TimeoutError(
                    f"Memory admission timed out after {timeout_s}s "
                    f"(reserved={self.active_reserved_gb():.1f} GB, need {estimate_gb:.1f} GB)"
                )
            self._sleep(self._config.poll_s)

    def release(self, token: str) -> None:
        with self._lock:
            self._active.pop(token, None)
