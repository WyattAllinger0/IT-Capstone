from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx

from film_pipeline.ledger import emit_model_comparison
from film_pipeline.profiles import workflow_path_for_candidate, workflow_path_for_tier
from film_pipeline.settings import get_settings


def _inject_prompt(workflow: dict[str, Any], prompt: str) -> dict[str, Any]:
    """Best-effort: set first CLIPTextEncode-style node inputs.text."""
    for node in workflow.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if isinstance(inputs, dict) and "text" in inputs:
            class_type = node.get("class_type", "")
            if "CLIP" in class_type or "Text" in class_type:
                inputs["text"] = prompt
                break
    return workflow


def best_effort_output_path(history: dict[str, Any]) -> str | None:
    """Parse ComfyUI history outputs for a relative output path (shape varies by workflow)."""
    outputs = history.get("outputs") or {}
    if not isinstance(outputs, dict):
        return None
    for node_out in outputs.values():
        if not isinstance(node_out, dict):
            continue
        for kind in ("gifs", "videos", "images"):
            items = node_out.get(kind)
            if not items:
                continue
            first = items[0]
            if isinstance(first, dict):
                fname = first.get("filename") or first.get("name")
                sub = first.get("subfolder") or ""
                if fname:
                    return f"{sub}/{fname}".strip("/") if sub else str(fname)
            elif isinstance(first, str):
                return first
    return None


def load_workflow(tier: str) -> dict[str, Any]:
    path = workflow_path_for_tier(tier)
    return load_workflow_path(path)


def load_workflow_path(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(
            f"Workflow missing: {path}. Export from ComfyUI (see docs/runbooks/workbench-local.md)."
        )
    return json.loads(path.read_text(encoding="utf-8"))


def queue_prompt(
    workflow: dict[str, Any],
    *,
    client_id: str = "film-workbench",
    base_url: str | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    url = (base_url or settings.comfyui_url).rstrip("/") + "/prompt"
    body = {"prompt": workflow, "client_id": client_id}
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(url, json=body)
        resp.raise_for_status()
        return resp.json()


def wait_for_history(
    prompt_id: str,
    *,
    timeout_s: float = 600.0,
    poll_s: float = 2.0,
    base_url: str | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    base = (base_url or settings.comfyui_url).rstrip("/")
    deadline = time.time() + timeout_s
    with httpx.Client(timeout=30.0) as client:
        while time.time() < deadline:
            resp = client.get(f"{base}/history/{prompt_id}")
            resp.raise_for_status()
            data = resp.json()
            if prompt_id in data:
                return data[prompt_id]
            time.sleep(poll_s)
    raise TimeoutError(f"ComfyUI job {prompt_id} did not finish within {timeout_s}s")


def execute_workflow(
    workflow: dict[str, Any],
    prompt: str,
    *,
    seed: int | None = None,
    comfy_url: str | None = None,
    timeout_s: float = 120.0,
) -> dict[str, Any]:
    settings = get_settings()
    base = comfy_url or settings.comfyui_url
    t0 = time.time()
    workflow = _inject_prompt(dict(workflow), prompt)
    if seed is not None:
        for node in workflow.values():
            if isinstance(node, dict):
                inputs = node.get("inputs")
                if isinstance(inputs, dict) and "seed" in inputs:
                    inputs["seed"] = seed
                    break

    queued = queue_prompt(workflow, base_url=base)
    prompt_id = queued.get("prompt_id")
    history = wait_for_history(prompt_id, base_url=base, timeout_s=timeout_s)
    wall = time.time() - t0
    output_path = best_effort_output_path(history)
    return {
        "prompt_id": prompt_id,
        "history": history,
        "wall_seconds": wall,
        "output_path": output_path,
        "comfyui_url": base,
    }


def generate_smoke(
    tier: str,
    prompt: str,
    *,
    seed: int | None = None,
    host_profile: str | None = None,
    comfy_url: str | None = None,
    condition: str | None = None,
    scene_id: str | None = None,
    attempt: int | None = None,
    prompting_variant: str | None = None,
    model_candidate: str | None = None,
    **metadata: Any,
) -> dict[str, Any]:
    from film_pipeline.ledger import emit_video_gen
    from film_pipeline.prompting import effective_variant_id

    workflow = load_workflow(tier)
    variant = effective_variant_id(prompting_variant)
    result = execute_workflow(workflow, prompt, seed=seed, comfy_url=comfy_url)
    base = result["comfyui_url"]
    wall = float(result["wall_seconds"])
    emit_extra: dict[str, Any] = {"prompt_id": result["prompt_id"], "comfyui_url": base}
    if result.get("output_path"):
        emit_extra["output_path"] = result["output_path"]

    emit_video_gen(
        tier=tier,
        host_profile=host_profile,
        gpu_seconds=wall,
        wall_seconds=wall,
        outcome="ok",
        extra=emit_extra,
        condition=condition,
        scene_id=scene_id,
        attempt=attempt,
        prompting_variant=variant,
        model_candidate=model_candidate,
        **metadata,
    )
    return {
        "prompt_id": result["prompt_id"],
        "history": result["history"],
        "wall_seconds": wall,
        "output_path": result.get("output_path"),
    }


def generate_for_candidate(
    candidate_id: str,
    prompt: str,
    *,
    seed: int | None = None,
    host_profile: str | None = None,
    tier: str | None = None,
    prompt_set_id: str | None = None,
    prompt_id: str | None = None,
    comparison_job_id: str | None = None,
    prompting_variant: str | None = None,
    comfy_url: str | None = None,
    timeout_s: float = 120.0,
) -> dict[str, Any]:
    from film_pipeline.prompting import effective_variant_id

    path = workflow_path_for_candidate(candidate_id)
    workflow = load_workflow_path(path)
    result = execute_workflow(workflow, prompt, seed=seed, comfy_url=comfy_url, timeout_s=timeout_s)
    wall = float(result["wall_seconds"])
    variant = effective_variant_id(prompting_variant)
    emit_extra: dict[str, Any] = {
        "comfy_prompt_id": result["prompt_id"],
        "comfyui_url": result["comfyui_url"],
        "prompt_set_id": prompt_set_id,
        "prompt_id": prompt_id,
        "seed": seed,
        "comparison_job_id": comparison_job_id,
    }
    if result.get("output_path"):
        emit_extra["output_path"] = result["output_path"]

    emit_result = emit_model_comparison(
        candidate_id=candidate_id,
        host_profile=host_profile,
        tier=tier,
        gpu_seconds=wall,
        wall_seconds=wall,
        outcome="ok",
        extra=emit_extra,
        scene_id=prompt_id,
        condition="comparison",
        prompting_variant=variant,
    )
    return {
        "prompt_id": result["prompt_id"],
        "history": result["history"],
        "wall_seconds": wall,
        "output_path": result.get("output_path"),
        "event_id": emit_result.get("event_id"),
    }


def ping(base_url: str | None = None) -> bool:
    settings = get_settings()
    base = (base_url or settings.comfyui_url).rstrip("/")
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(f"{base}/system_stats")
            return resp.status_code == 200
    except httpx.HTTPError:
        return False
