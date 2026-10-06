from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from film_pipeline.events_server import app, reset_conn_for_tests


def test_duplicate_event_id_returns_200(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EVENTS_API_KEY", "dev-key-change-me")
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    db = tmp_path / "events.db"
    reset_conn_for_tests(db)
    client = TestClient(app)
    payload = {
        "event_id": "11111111-1111-1111-1111-111111111111",
        "event_type": "video_gen",
        "tier": "preview",
    }
    headers = {"X-API-Key": "dev-key-change-me"}
    r1 = client.post("/v1/events", json=payload, headers=headers)
    assert r1.status_code == 201
    assert r1.json()["status"] == "inserted"

    r2 = client.post("/v1/events", json=payload, headers=headers)
    assert r2.status_code == 200
    assert r2.json()["status"] == "duplicate"

    listed = client.get("/v1/events", headers=headers).json()["events"]
    assert len(listed) == 1
