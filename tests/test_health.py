from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from workbench.app import app


def test_health_endpoint() -> None:
    client = TestClient(app)
    with patch("workbench.app.comfy_client.ping", return_value=False):
        with patch("workbench.app.ollama_client.ping", return_value=True):
            with patch("httpx.Client") as mock_client:
                instance = mock_client.return_value.__enter__.return_value
                instance.get.return_value.status_code = 200
                resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["workbench"] == "ok"
    assert body["events_store"] is True
    assert body["comfyui"] is False
    assert body["lm"] is True


def test_candidates_endpoint() -> None:
    client = TestClient(app)
    resp = client.get("/api/candidates?profile=5070")
    assert resp.status_code == 200
    data = resp.json()
    assert data["profile"] == "5070"
    ids = {c["id"] for c in data["candidates"]}
    assert "wan22" in ids
