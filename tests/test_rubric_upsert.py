from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from film_pipeline import reporting
from workbench.app import app


def test_upsert_replaces_dimension_row(repo_tmp) -> None:
    path = repo_tmp / "data" / "eval" / "rubric-scores.csv"
    reporting.upsert_rubric_row(
        {
            "recorded_at": "t1",
            "scene_id": "s1",
            "comparison_event_id": "ev1",
            "reviewer_name": "Alex",
            "iteration": 1,
            "dimension": "visual",
            "score": 3,
            "condition": "comparison",
            "host_profile": "5070",
            "notes": "",
            "event_id": "e1",
        },
        path=path,
    )
    reporting.upsert_rubric_row(
        {
            "recorded_at": "t2",
            "scene_id": "s1",
            "comparison_event_id": "ev1",
            "reviewer_name": "Alex",
            "iteration": 1,
            "dimension": "visual",
            "score": 5,
            "condition": "comparison",
            "host_profile": "5070",
            "notes": "",
            "event_id": "e2",
        },
        path=path,
    )
    rows = reporting.read_rubric_rows(path)
    visual = [r for r in rows if r.get("dimension") == "visual"]
    assert len(visual) == 1
    assert float(visual[0]["score"]) == 5.0


def test_csv_wins_over_stale_events(repo_tmp) -> None:
    path = repo_tmp / "data" / "eval" / "rubric-scores.csv"
    reporting.upsert_rubric_row(
        {
            "recorded_at": "t1",
            "scene_id": "s1",
            "comparison_event_id": "ev1",
            "reviewer_name": "Alex",
            "iteration": 1,
            "dimension": "visual",
            "score": 5,
            "condition": "comparison",
            "host_profile": "5070",
            "notes": "",
            "event_id": "csv-ev",
        },
        path=path,
    )
    events = [
        {
            "event_type": "rubric_score",
            "event_id": "old-ev",
            "extra": {
                "comparison_event_id": "ev1",
                "reviewer_name": "Alex",
                "dimension": "visual",
                "score": 2,
                "scene_id": "s1",
            },
        }
    ]
    rows = reporting._combined_rubric_rows(events, csv_path=path)
    visual = [r for r in rows if r.get("dimension") == "visual"]
    assert len(visual) == 1
    assert visual[0]["score"] == 5.0


def test_delete_suppresses_events_only_scores(repo_tmp) -> None:
    reporting.delete_rubric_for_reviewer(comparison_event_id="ev-x", reviewer_name="Sam")
    events = [
        {
            "event_type": "rubric_score",
            "event_id": "e1",
            "extra": {
                "comparison_event_id": "ev-x",
                "reviewer_name": "Sam",
                "dimension": "visual",
                "score": 4,
                "scene_id": "s",
            },
        }
    ]
    scores = reporting.rubric_scores_for_reviewer(
        comparison_event_id="ev-x",
        reviewer_name="Sam",
        events=events,
    )
    assert scores == {}


def test_rubric_batch_and_delete(repo_tmp) -> None:
    client = TestClient(app)
    dims = reporting.load_rubric_config()["dimensions"]
    scores = {d["id"]: 4.0 for d in dims if d.get("id")}

    with patch("workbench.app.emit", return_value={"event_id": "x", "stored": True}):
        resp = client.post(
            "/api/rubric/batch",
            json={
                "scene_id": "cafe-short",
                "comparison_event_id": "ev-batch",
                "reviewer_name": "Jordan",
                "scores": scores,
            },
        )
    assert resp.status_code == 200
    assert resp.json()["saved_dimensions"] == len(scores)

    with patch("workbench.app._fetch_events", return_value=[]):
        get_resp = client.get(
            "/api/rubric/for-reviewer",
            params={"comparison_event_id": "ev-batch", "reviewer_name": "Jordan"},
        )
    assert get_resp.status_code == 200
    assert get_resp.json()["found"] is True

    del_resp = client.delete(
        "/api/rubric/for-reviewer",
        params={"comparison_event_id": "ev-batch", "reviewer_name": "Jordan"},
    )
    assert del_resp.status_code == 200
    assert del_resp.json()["removed_rows"] == len(scores)
