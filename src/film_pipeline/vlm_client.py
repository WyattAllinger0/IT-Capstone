from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import httpx

from film_pipeline.kulla_session import run_planner_session
from film_pipeline.ledger import emit_llm_call
from film_pipeline.settings import get_settings


class VlmUnavailableError(RuntimeError):
    pass


def _model_name() -> str:
    settings = get_settings()
    return settings.vlm_model or settings.ollama_model


def _encode_image(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def chat_evaluate(
    *,
    system_prompt: str,
    user_text: str,
    image_paths: list[Path] | None = None,
    host_profile: str | None = None,
    scene_id: str | None = None,
    project_id: str | None = None,
    **metadata: Any,
) -> dict[str, Any]:
    settings = get_settings()

    def _call() -> dict[str, Any]:
        url = settings.ollama_url.rstrip("/") + "/api/chat"
        images_b64 = [_encode_image(p) for p in (image_paths or []) if p.is_file()]
        user_message: dict[str, Any] = {"role": "user", "content": user_text}
        if images_b64:
            user_message["images"] = images_b64
        body = {
            "model": _model_name(),
            "stream": False,
            "messages": [
                {"role": "system", "content": system_prompt},
                user_message,
            ],
        }
        with httpx.Client(timeout=180.0) as client:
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

        parsed: dict[str, Any] = {}
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            parsed = {"summary": content.strip(), "dimension_scores": {}, "pass": False}

        extra: dict[str, Any] = {"project_id": project_id, "film_step": "evaluate"}
        emit_llm_call(
            host_profile=host_profile,
            model=_model_name(),
            purpose="vlm",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total,
            outcome="ok",
            scene_id=scene_id,
            condition=metadata.get("condition"),
            extra=extra,
        )
        return {
            "raw": content,
            "dimension_scores": parsed.get("dimension_scores") or {},
            "summary": parsed.get("summary") or "",
            "pass": bool(parsed.get("pass")),
            "images_used": len(images_b64),
        }

    return run_planner_session(_call, purpose="vlm")


def ping(base_url: str | None = None) -> bool:
    settings = get_settings()
    base = (base_url or settings.ollama_url).rstrip("/")
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(f"{base}/api/tags")
            return resp.status_code == 200
    except httpx.HTTPError:
        return False
