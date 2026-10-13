from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from film_pipeline import comfy_client, frames, ollama_client, vlm_client
from film_pipeline.agent.roles import EVALUATOR_SYSTEM, PLANNER_SYSTEM
from film_pipeline.agent.session_store import FilmProject, SceneRecord, mirror_story_bible_file
from film_pipeline.agent.story_bible import StoryBible
from film_pipeline.kulla_session import run_planner_session
from film_pipeline.ledger import emit_llm_call
from film_pipeline.reporting import load_rubric_config
from film_pipeline.settings import get_settings


class OllamaUnavailableError(RuntimeError):
    pass


def _require_ollama() -> None:
    if not ollama_client.ping():
        raise OllamaUnavailableError(
            "Ollama is not reachable; set OLLAMA_URL and start Ollama (e.g. ollama serve)"
        )


def _require_comfy() -> None:
    if not comfy_client.ping():
        from film_pipeline.comparison import ComfyUnavailableError

        raise ComfyUnavailableError("ComfyUI is not reachable; set COMFYUI_URL and start ComfyUI")


def run_plan(project: FilmProject) -> FilmProject:
    _require_ollama()
    settings = get_settings()
    bible_ctx = project.story_bible.to_context_block()
    user_content = (
        f"Concept: {project.concept}\n\nStory bible:\n{bible_ctx}\n\n"
        "Plan the capstone short film."
    )

    def _call() -> dict[str, Any]:
        url = settings.ollama_url.rstrip("/") + "/api/chat"
        body = {
            "model": settings.ollama_model,
            "stream": False,
            "messages": [
                {"role": "system", "content": PLANNER_SYSTEM},
                {"role": "user", "content": user_content},
            ],
        }
        with httpx.Client(timeout=180.0) as client:
            resp = client.post(url, json=body)
            resp.raise_for_status()
            data = resp.json()
        content = data.get("message", {}).get("content", "")
        prompt_tokens = data.get("prompt_eval_count")
        completion_tokens = data.get("eval_count")
        total = None
        if prompt_tokens is not None and completion_tokens is not None:
            total = int(prompt_tokens) + int(completion_tokens)
        emit_llm_call(
            host_profile=project.profile,
            model=settings.ollama_model,
            purpose="film_plan",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total,
            outcome="ok",
            condition=project.condition,
            extra={"project_id": project.project_id, "film_step": "plan"},
        )
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Planner returned non-JSON; check Ollama model. Raw: {content[:200]}") from exc

    parsed = run_planner_session(_call, purpose="film_plan")
    project.story_bible = StoryBible.model_validate(
        {
            "logline": parsed.get("logline") or project.story_bible.logline,
            "tone": parsed.get("tone") or "",
            "visual_style": parsed.get("visual_style") or "",
            "characters": parsed.get("characters") or [],
            "constraints": parsed.get("constraints") or [],
        }
    )
    scenes_raw = parsed.get("scenes") or []
    project.scenes = []
    for entry in scenes_raw:
        sid = str(entry.get("scene_id") or "").strip()
        if not sid:
            continue
        project.scenes.append(
            SceneRecord(
                scene_id=sid,
                title=str(entry.get("title") or sid),
                beat=str(entry.get("beat") or ""),
                duration_hint_s=entry.get("duration_hint_s"),
                status="pending",
            )
        )
    if not project.scenes:
        raise ValueError("Planner produced no scenes; refine the concept and retry.")
    project.status = "plan_pending"
    project.plan_approved = False
    mirror_story_bible_file(project)
    return project


def run_scene_generate(project: FilmProject, scene_id: str) -> FilmProject:
    _require_comfy()
    scene = project.scene(scene_id)
    if not scene:
        raise ValueError(f"Unknown scene: {scene_id}")
    if not project.plan_approved:
        raise ValueError("Approve the plan before generating scenes.")
    idea = scene.beat or scene.title or project.concept
    plan = ollama_client.plan_scene_prompt(
        idea,
        host_profile=project.profile,
        condition=project.condition,
        scene_id=scene_id,
        attempt=scene.attempt,
        prompting_variant=project.prompting_variant,
        project_id=project.project_id,
    )
    scene.scene_prompt = plan.get("scene_prompt") or idea
    scene.negative_prompt = plan.get("negative_prompt") or ""
    scene.status = "generating"
    scene.last_error = None
    try:
        video = comfy_client.generate_smoke(
            project.tier,
            scene.scene_prompt,
            host_profile=project.profile,
            condition=project.condition,
            scene_id=scene_id,
            attempt=scene.attempt,
            prompting_variant=project.prompting_variant,
            project_id=project.project_id,
        )
    except Exception as exc:
        scene.status = "failed"
        scene.last_error = str(exc)
        project.status = "failed"
        raise
    scene.output_path = video.get("output_path")
    scene.status = "generated"
    project.status = "in_progress"
    return project


def _eval_dimensions() -> list[str]:
    rubric = load_rubric_config()
    dims = [str(d["id"]) for d in rubric.get("dimensions", []) if d.get("id")]
    if len(dims) >= 3:
        return dims
    return dims or ["narrative", "visual", "motion"]


def run_scene_evaluate(project: FilmProject, scene_id: str) -> FilmProject:
    _require_ollama()
    scene = project.scene(scene_id)
    if not scene:
        raise ValueError(f"Unknown scene: {scene_id}")
    if not scene.output_path:
        raise ValueError(
            "No clip path on scene; run generate first or set output_path to an existing file."
        )
    clip = Path(scene.output_path)
    if not clip.is_file():
        raise ValueError(
            f"Clip not found at {scene.output_path!r}; generate again or fix the path."
        )
    frame_paths, frame_meta = frames.extract_keyframes(clip)
    dims = _eval_dimensions()
    dim_list = ", ".join(dims)
    user_text = (
        f"Scene id: {scene_id}\n"
        f"Beat: {scene.beat}\n"
        f"Prompt: {scene.scene_prompt}\n"
        f"Score these dimensions (1-5): {dim_list}\n"
        f"Frames extracted: {frame_meta.get('frame_count', 0)} ({frame_meta.get('reason') or 'ok'})"
    )
    scene.status = "evaluating"
    result = vlm_client.chat_evaluate(
        system_prompt=EVALUATOR_SYSTEM,
        user_text=user_text,
        image_paths=frame_paths or None,
        host_profile=project.profile,
        scene_id=scene_id,
        project_id=project.project_id,
        condition=project.condition,
    )
    scene.evaluation = {
        "dimension_scores": result.get("dimension_scores") or {},
        "summary": result.get("summary") or "",
        "pass": result.get("pass"),
        "frames": frame_meta,
        "dimensions_requested": dims,
    }
    scene.status = "evaluated"
    return project


def run_quick_plan_and_clip(
    *,
    profile: str,
    tier: str,
    idea: str,
    seed: int | None = None,
    condition: str | None = None,
    scene_id: str | None = None,
    attempt: int | None = None,
    prompting_variant: str | None = None,
    model_candidate: str | None = None,
) -> dict[str, Any]:
    """Legacy agent shortcut: plan one prompt then Comfy smoke generate."""
    _require_ollama()
    plan = ollama_client.plan_scene_prompt(
        idea,
        host_profile=profile,
        condition=condition,
        scene_id=scene_id,
        attempt=attempt,
        prompting_variant=prompting_variant,
        model_candidate=model_candidate,
    )
    _require_comfy()
    video = comfy_client.generate_smoke(
        tier,
        plan["scene_prompt"],
        seed=seed,
        host_profile=profile,
        condition=condition,
        scene_id=scene_id,
        attempt=attempt,
        prompting_variant=prompting_variant,
        model_candidate=model_candidate,
    )
    return {"plan": plan, "video": video, "deprecated": "Use Film tab project flow; this endpoint is a shortcut."}
