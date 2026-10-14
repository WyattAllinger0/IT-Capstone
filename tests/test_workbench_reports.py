from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from workbench.app import app


def test_proposal_tables_endpoint() -> None:
    client = TestClient(app)
    resp = client.get("/api/proposal/tables")
    assert resp.status_code == 200
    body = resp.json()
    assert "table_1" in body["tables"]


def test_reports_series_unknown_chart() -> None:
    client = TestClient(app)
    with patch("workbench.app._fetch_events", return_value=[]):
        resp = client.get("/api/reports/series?chart=not_real")
    assert resp.status_code == 400


def test_reports_series_empty_rubric() -> None:
    client = TestClient(app)
    with patch("workbench.app._fetch_events", return_value=[]):
        resp = client.get("/api/reports/series?chart=rubric_by_iteration")
    assert resp.status_code == 200
    assert resp.json()["empty"] is True


def test_rubric_post_writes_csv_and_emits(repo_tmp) -> None:
    client = TestClient(app)
    with patch("workbench.app.emit", return_value={"event_id": "abc", "stored": True}) as mock_emit:
        resp = client.post(
            "/api/rubric",
            json={
                "scene_id": "scene-test",
                "reviewer_name": "Test Reviewer",
                "dimension": "visual",  # id from config/rubric.yaml
                "score": 4.5,
                "iteration": 2,
                "condition": "baseline",
                "notes": "unit",
            },
        )
    assert resp.status_code == 200
    mock_emit.assert_called_once()
    assert mock_emit.call_args.args[0] == "rubric_score"
    csv_path = repo_tmp / "data" / "eval" / "rubric-scores.csv"
    assert csv_path.is_file()
    text = csv_path.read_text(encoding="utf-8")
    assert "scene-test" in text
    assert "4.5" in text
