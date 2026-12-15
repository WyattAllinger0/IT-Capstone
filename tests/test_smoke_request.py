from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from workbench.app import app


def test_smoke_rejects_disallowed_tier() -> None:
    client = TestClient(app)
    resp = client.post(
        "/api/generate/smoke",
        json={
            "profile": "5070",
            "tier": "production",
            "prompt": "test clip",
        },
    )
    assert resp.status_code == 400


def test_smoke_requires_prompt() -> None:
    client = TestClient(app)
    resp = client.post(
        "/api/generate/smoke",
        json={"profile": "5070", "tier": "smoke", "prompt": ""},
    )
    assert resp.status_code == 422


def test_smoke_passes_metadata_to_comfy_client() -> None:
    client = TestClient(app)
    with patch("workbench.app.comfy_client.generate_smoke", return_value={"ok": True}) as mock_gen:
        resp = client.post(
            "/api/generate/smoke",
            json={
                "profile": "5070",
                "tier": "smoke",
                "prompt": "ocean waves",
                "condition": "baseline",
                "scene_id": "s1",
                "attempt": 2,
                "prompting_variant": "short",
                "model_candidate": "wan22",
            },
        )
    assert resp.status_code == 200
    mock_gen.assert_called_once()
    kwargs = mock_gen.call_args.kwargs
    assert kwargs["host_profile"] == "5070"
    assert kwargs["condition"] == "baseline"
    assert kwargs["scene_id"] == "s1"
    assert kwargs["attempt"] == 2
    assert kwargs["prompting_variant"] == "short"
    assert kwargs["model_candidate"] == "wan22"


