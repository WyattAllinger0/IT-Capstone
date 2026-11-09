from __future__ import annotations

import subprocess
import threading
from pathlib import Path
from typing import Optional


def query_mem_available_gb() -> Optional[float]:
    """Linux MemAvailable from /proc/meminfo (Spark unified memory fallback)."""
    try:
        text = Path("/proc/meminfo").read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("MemAvailable:"):
            parts = line.split()
            if len(parts) >= 2:
                kb = float(parts[1])
                return kb / (1024 * 1024)
    return None


def query_gpu_memory_total_mb(gpu_index: int = 0) -> Optional[float]:
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.total",
                "--format=csv,noheader,nounits",
                f"--id={gpu_index}",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode != 0:
            return None
        line = (result.stdout or "").strip().splitlines()
        if not line:
            return None
        return float(line[0].strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _sum_compute_apps_used_mb() -> Optional[float]:
    """Sum per-process GPU memory (MiB) across compute apps.

    Used on unified-memory GPUs (DGX Spark / GB10) where memory.used is [N/A].
    Returns None if nvidia-smi is unavailable or fails.
    """
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-compute-apps=used_memory",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    total = 0.0
    for raw in (result.stdout or "").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            total += float(raw)
        except ValueError:
            continue  # e.g. [N/A] for a process
    return total


def query_gpu_memory_used_mb(gpu_index: int = 0) -> Optional[float]:
    """Return current GPU memory used in MiB, or None if nvidia-smi is unavailable.

    Prefers memory.used. On DGX Spark (unified memory) that field is [N/A], so fall
    back to summing per-process used_memory from --query-compute-apps.
    """
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.used",
                "--format=csv,noheader,nounits",
                f"--id={gpu_index}",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    line = (result.stdout or "").strip().splitlines()
    if line:
        try:
            return float(line[0].strip())
        except ValueError:
            pass  # [N/A] on unified memory; use per-process sum below
    return _sum_compute_apps_used_mb()


class GpuMemoryPeakTracker:
    """Poll nvidia-smi while a Comfy job runs; track peak memory.used (MiB)."""

    def __init__(self, *, poll_s: float = 1.5, gpu_index: int = 0) -> None:
        self.poll_s = poll_s
        self.gpu_index = gpu_index
        self.peak_mb: Optional[float] = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _poll_loop(self) -> None:
        while not self._stop.is_set():
            used = query_gpu_memory_used_mb(self.gpu_index)
            if used is not None:
                if self.peak_mb is None or used > self.peak_mb:
                    self.peak_mb = used
            self._stop.wait(self.poll_s)

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None
