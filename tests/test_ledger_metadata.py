from __future__ import annotations

from unittest.mock import patch

import pytest

from film_pipeline.ledger import emit_llm_call, emit_video_gen


@pytest.fixture(autouse=True)
def clear_settings_cache() -> None:
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_emit_video_gen_merges_pdf_metadata_into_extra(repo_tmp) -> None:
    captured: dict = {}

    def fake_post(payload: dict) -> tuple[int, dict]:
        captured.update(payload)
        return 201, {"status": "inserted"}

    with patch("film_pipeline.ledger._post_event", side_effect=fake_post):
        emit_video_gen(
            tier="smoke",
            host_profile="5070",
            gpu_seconds=1.0,
            condition="baseline",
            scene_id="s1",
            model_candidate="wan22",
        )

    extra = captured.get("extra") or {}
    assert extra.get("condition") == "baseline"
    assert extra.get("scene_id") == "s1"
    assert extra.get("model_candidate") == "wan22"
    assert captured.get("tier") == "smoke"


def test_emit_llm_call_merges_pdf_metadata_into_extra(repo_tmp) -> None:
    captured: dict = {}

    def fake_post(payload: dict) -> tuple[int, dict]:
        captured.update(payload)
        return 201, {"status": "inserted"}

    with patch("film_pipeline.ledger._post_event", side_effect=fake_post):
        emit_llm_call(
            host_profile="5070",
            model="qwen2.5:7b",
            purpose="plan",
            total_tokens=100,
            scene_id="s2",
            condition="agentic",
        )

    extra = captured.get("extra") or {}
    assert extra.get("scene_id") == "s2"
    assert extra.get("condition") == "agentic"
