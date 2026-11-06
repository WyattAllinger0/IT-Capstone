from __future__ import annotations

from film_pipeline.segment_run import _segment_count, build_segment_prompts


def test_segment_count_60_over_4() -> None:
    assert _segment_count(60, 4) == 15


def test_build_segment_prompts_extra_length() -> None:
    prompts = build_segment_prompts("base", segment_count=2, extra_prompts=["a", "b"])
    assert [p["text"] for p in prompts] == ["a", "b"]
