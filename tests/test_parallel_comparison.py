from __future__ import annotations

import threading
from unittest.mock import patch

from film_pipeline import comparison
from film_pipeline.profiles import resolve_comparison_parallelism


def test_spark_profile_parallelism_default() -> None:
    assert resolve_comparison_parallelism("spark") == 3


def test_5070_profile_parallelism_default() -> None:
    assert resolve_comparison_parallelism("5070") == 1


def test_parallel_compare_routes_comfy_urls(monkeypatch) -> None:
    lock = threading.Lock()
    urls: list[str] = []

    def fake_generate(*args, comfy_url=None, **kwargs):
        with lock:
            urls.append(str(comfy_url))
        return {
            "wall_seconds": 1.0,
            "output_path": "/tmp/x.mp4",
            "event_id": "ev",
            "comfyui_url": comfy_url,
        }

    monkeypatch.setattr(comparison, "comfy_preflight_ok", lambda *a, **k: True)
    monkeypatch.setattr(comparison.comfy_client, "generate_for_candidate", fake_generate)

    summary = comparison.run_custom_queue_batch(
        profile="spark",
        candidate_ids=["ltx23", "hunyuan", "wan22_14b"],
        prompt_texts=["p1"],
        iterations=1,
    )
    assert summary["totals"]["ok"] == 3
    assert summary["execution"]["comparison_parallelism"] == 3
    assert len(urls) == 3
    assert len(set(urls)) == 3
