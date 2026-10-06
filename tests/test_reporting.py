from __future__ import annotations

from pathlib import Path

import pytest

from film_pipeline import reporting


def test_load_proposal_tables_has_table_1(repo_tmp: Path) -> None:
    tables = reporting.load_proposal_tables()
    assert "table_1" in tables
    assert tables["table_1"].get("rows")


def test_rubric_by_iteration_from_events() -> None:
    events = [
        {
            "event_type": "rubric_score",
            "iteration": 1,
            "dimension": "visual",
            "score": 4,
        },
        {
            "event_type": "rubric_score",
            "iteration": 2,
            "dimension": "visual",
            "score": 5,
        },
    ]
    series = reporting.build_series("rubric_by_iteration", events)
    assert series["empty"] is False
    assert series["labels"] == ["1", "2"]
    assert series["datasets"][0]["data"] == [4.0, 5.0]


def test_rubric_by_iteration_empty() -> None:
    series = reporting.build_series("rubric_by_iteration", [])
    assert series["empty"] is True


def test_agentic_vs_direct_classifies_by_condition() -> None:
    events = [
        {"event_type": "video_gen", "gpu_seconds": 10, "condition": "agentic-baseline"},
        {"event_type": "video_gen", "gpu_seconds": 5, "condition": "direct"},
    ]
    series = reporting.build_series("agentic_vs_direct", events)
    assert series["empty"] is False
    assert series["datasets"][0]["data"] == [10.0, 5.0]


def test_quality_cost_per_minute_with_gpu_and_rubric(repo_tmp: Path) -> None:
    csv_path = repo_tmp / "data" / "eval" / "rubric-scores.csv"
    reporting.append_rubric_row(
        {
            "recorded_at": "2026-01-01T00:00:00Z",
            "scene_id": "s1",
            "iteration": 1,
            "dimension": "visual",
            "score": 4,
            "condition": "",
            "host_profile": "5070",
            "notes": "",
            "event_id": "e1",
        },
        path=csv_path,
    )
    events = [{"event_type": "video_gen", "gpu_seconds": 3600, "host_profile": "5070"}]
    series = reporting.build_series(
        "quality_cost_per_minute",
        events,
        csv_path=csv_path,
    )
    assert series["empty"] is False
    assert series["meta"]["total_gpu_seconds"] == 3600.0


def test_rubric_dedupes_csv_and_matching_event(repo_tmp: Path) -> None:
    csv_path = repo_tmp / "data" / "eval" / "rubric-scores.csv"
    reporting.append_rubric_row(
        {
            "recorded_at": "2026-01-01T00:00:00Z",
            "scene_id": "s1",
            "iteration": 1,
            "dimension": "visual",
            "score": 4,
            "condition": "",
            "host_profile": "5070",
            "notes": "",
            "event_id": "same-id",
        },
        path=csv_path,
    )
    events = [
        {
            "event_id": "same-id",
            "event_type": "rubric_score",
            "iteration": 1,
            "dimension": "visual",
            "score": 4,
        },
    ]
    series = reporting.build_series("rubric_by_iteration", events, csv_path=csv_path)
    assert series["datasets"][0]["data"] == [4.0]


def test_unknown_chart_raises() -> None:
    with pytest.raises(ValueError):
        reporting.build_series("not_a_chart", [])
