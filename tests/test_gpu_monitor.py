from __future__ import annotations

from unittest.mock import patch

from film_pipeline.gpu_monitor import GpuMemoryPeakTracker, query_gpu_memory_used_mb


def test_query_gpu_memory_parses_mib() -> None:
    with patch("subprocess.run") as mock_run:
        mock_run.return_value.returncode = 0
        mock_run.return_value.stdout = "11234\n"
        assert query_gpu_memory_used_mb() == 11234.0


def test_query_gpu_memory_falls_back_to_compute_apps_on_na() -> None:
    """DGX Spark: memory.used is [N/A]; sum per-process used_memory instead."""
    na = type("R", (), {"returncode": 0, "stdout": "[N/A]\n"})()
    apps = type("R", (), {"returncode": 0, "stdout": "34369\n"})()
    with patch("subprocess.run", side_effect=[na, apps]):
        assert query_gpu_memory_used_mb() == 34369.0


def test_peak_tracker_records_max() -> None:
    import time

    tracker = GpuMemoryPeakTracker(poll_s=0.01)
    with patch(
        "film_pipeline.gpu_monitor.query_gpu_memory_used_mb",
        side_effect=[1000.0, 8000.0, 7000.0, None],
    ):
        tracker.start()
        time.sleep(0.06)
        tracker.stop()
    assert tracker.peak_mb == 8000.0
