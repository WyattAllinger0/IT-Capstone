from __future__ import annotations

import json
from typing import Any

import httpx

from film_pipeline.kulla_session import run_planner_session
from film_pipeline.ledger import emit_llm_call
from film_pipeline.prompting import planner_system_suffix
from film_pipeline.settings import get_settings


def plan_scene_prompt(
    user_prompt: str,
    *,
    host_profile: str | None = None,
    condition: str | None = None,
    scene_id: str | None = None,
    attempt: int | None = None,
    prompting_variant: str | None = None,
    model_candidate: str | None = None,
    **metadata: Any,
) -> dict[str, Any]:
    settings = get_settings()

    def _call() -> dict[str, Any]:
        url = settings.ollama_url.rstrip("/") + "/api/chat"
        system_base = (
            "You expand a short video idea into a single ComfyUI/Wan scene prompt. "
            'Reply with JSON only: {"scene_prompt": string, "negative_prompt": string}'
        )
        system_base += planner_system_suffix(prompting_variant)
        body = {
            "model": settings.ollama_model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system_base},
                {"role": "user", "content": user_prompt},
            ],
        }
        with httpx.Client(timeout=120.0) as client:
            resp = client.post(url, json=body)
            resp.raise_for_status()
            data = resp.json()
        message = data.get("message", {})
        content = message.get("content", "")
        prompt_tokens = data.get("prompt_eval_count")
        completion_tokens = data.get("eval_count")
        total = None
        if prompt_tokens is not None and completion_tokens is not None:
            total = int(prompt_tokens) + int(completion_tokens)
        scene_prompt = user_prompt
        negative = ""
        try:
            parsed = json.loads(content)
            scene_prompt = parsed.get("scene_prompt", scene_prompt)
            negative = parsed.get("negative_prompt", "")
        except json.JSONDecodeError:
            scene_prompt = content.strip() or user_prompt

        emit_llm_call(
            host_profile=host_profile,
            model=settings.ollama_model,
            purpose="plan",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total,
            outcome="ok",
            condition=condition,
            scene_id=scene_id,
            attempt=attempt,
            prompting_variant=prompting_variant,
            model_candidate=model_candidate,
            **metadata,
        )
        return {
            "scene_prompt": scene_prompt,
            "negative_prompt": negative,
            "raw": content,
        }

    return run_planner_session(_call, purpose="plan")


def ping(base_url: str | None = None) -> bool:
    settings = get_settings()
    base = (base_url or settings.ollama_url).rstrip("/")
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(f"{base}/api/tags")
            return resp.status_code == 200
    except httpx.HTTPError:
        return False
