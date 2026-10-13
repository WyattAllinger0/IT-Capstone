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


def test_agent_passes_metadata_to_planner_and_comfy() -> None:
    client = TestClient(app)
    with patch("film_pipeline.agent.workflow.ollama_client.ping", return_value=True):
        with patch("film_pipeline.agent.workflow.comfy_client.ping", return_value=True):
            with patch("film_pipeline.ollama_client.plan_scene_prompt", return_value={"scene_prompt": "x"}) as mock_plan:
                with patch("film_pipeline.comfy_client.generate_smoke", return_value={"ok": True}) as mock_gen:
                    resp = client.post(
                        "/api/generate/agent",
                        json={
                            "profile": "5070",
                            "tier": "smoke",
                            "idea": "sunset",
                            "scene_id": "s9",
                            "condition": "agentic",
                        },
                    )
    assert resp.status_code == 200
    pk = mock_plan.call_args.kwargs
    assert pk["scene_id"] == "s9"
    assert pk["condition"] == "agentic"
    assert mock_gen.call_args.kwargs["scene_id"] == "s9"


def test_agent_returns_504_on_comfy_timeout() -> None:
    client = TestClient(app)
    with patch("film_pipeline.agent.workflow.ollama_client.ping", return_value=True):
        with patch("film_pipeline.agent.workflow.comfy_client.ping", return_value=True):
            with patch("film_pipeline.ollama_client.plan_scene_prompt", return_value={"scene_prompt": "x"}):
                with patch(
                    "film_pipeline.comfy_client.generate_smoke",
                    side_effect=TimeoutError("ComfyUI job x did not finish"),
                ):
                    resp = client.post(
                        "/api/generate/agent",
                        json={"profile": "5070", "tier": "smoke", "idea": "test"},
                    )
    assert resp.status_code == 504
