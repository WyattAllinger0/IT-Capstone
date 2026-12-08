from __future__ import annotations

import json
from pathlib import Path

from film_pipeline.comfy_client import _inject_seed, execute_workflow


def test_inject_noise_seed_on_wan_t2v_advanced_passes() -> None:
    """Mirrors Wan 2.2 dual KSamplerAdvanced: only the noisy pass is updated."""
    workflow = {
        "128:81": {
            "inputs": {
                "add_noise": "enable",
                "noise_seed": 923510416338945,
            },
            "class_type": "KSamplerAdvanced",
        },
        "128:78": {
            "inputs": {
                "add_noise": "disable",
                "noise_seed": 0,
            },
            "class_type": "KSamplerAdvanced",
        },
    }
    _inject_seed(workflow, 117)
    assert workflow["128:81"]["inputs"]["noise_seed"] == 117
    assert workflow["128:78"]["inputs"]["noise_seed"] == 0


def test_inject_classic_ksampler_seed() -> None:
    workflow = {
        "3": {
            "inputs": {"seed": 999, "steps": 20},
            "class_type": "KSampler",
        }
    }
    _inject_seed(workflow, 42)
    assert workflow["3"]["inputs"]["seed"] == 42


def test_execute_workflow_applies_seed_to_exported_wan_graph(monkeypatch) -> None:
    export = Path.home() / "Downloads/video_wan2_2_14B_t2v.json"
    if not export.is_file():
        return

    workflow = json.loads(export.read_text())
    captured: dict = {}

    def fake_queue(wf, base_url=None):
        captured["workflow"] = wf
        return {"prompt_id": "p1"}

    monkeypatch.setattr(
        "film_pipeline.comfy_client.queue_prompt",
        fake_queue,
    )
    monkeypatch.setattr(
        "film_pipeline.comfy_client.wait_for_history",
        lambda *a, **k: {"outputs": {}},
    )

    execute_workflow(workflow, "test prompt", seed=2026, comfy_url="http://127.0.0.1:8188")
    wf = captured["workflow"]
    high = wf["128:81"]["inputs"]
    low = wf["128:78"]["inputs"]
    assert high["noise_seed"] == 2026
    assert high["add_noise"] == "enable"
    assert low["noise_seed"] == 0
    assert wf["128:89"]["inputs"]["text"] == "test prompt"