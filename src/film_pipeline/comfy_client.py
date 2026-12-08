from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import httpx

from film_pipeline.ledger import emit_model_comparison
from film_pipeline.profiles import (
    resolve_comparison_poll_s,
    resolve_comparison_timeout_s,
    workflow_path_for_candidate,
    workflow_path_for_tier,
)
from film_pipeline.settings import get_settings, repo_root


def resolve_comfy_output_path(relative: str | None) -> Path | None:
    """Map Comfy history relative path to a local filesystem path."""
    if not relative or not str(relative).strip():
        return None
    rel = Path(str(relative).strip())
    if rel.is_absolute() and rel.is_file():
        return rel
    settings = get_settings()
    env_root = (settings.comfy_output_dir or os.environ.get("COMFY_OUTPUT_DIR") or "").strip()
    candidates: list[Path] = []
    if env_root:
        candidates.append(Path(env_root))
    candidates.extend(
        [
            repo_root() / "output",
            Path.home() / "ComfyUI" / "output",
            Path("/opt/ai/ComfyUI/output"),
        ]
    )
    for root in candidates:
        full = (root / rel).resolve()
        if full.is_file():
            return full
    return None


REFERENCE_STAGE_SUBDIR = "film-refs"


def resolve_comfy_input_dir() -> Path:
    """Comfy's input folder, where LoadImage resolves names it is given."""
    settings = get_settings()
    explicit = (settings.comfy_input_dir or os.environ.get("COMFY_INPUT_DIR") or "").strip()
    if explicit:
        return Path(explicit)
    out_root = (settings.comfy_output_dir or os.environ.get("COMFY_OUTPUT_DIR") or "").strip()
    if out_root:
        return Path(out_root).parent / "input"
    for root in (Path.home() / "ComfyUI" / "input", Path("/opt/ai/ComfyUI/input")):
        if root.is_dir():
            return root
    return repo_root() / "input"


def stage_reference_image(path: str | Path) -> str:
    """Copy a reference still into Comfy's input tree; return the name LoadImage expects.

    Content-hashed, so repeat runs with the same still copy nothing.
    """
    import hashlib
    import shutil

    src = Path(str(path)).expanduser()
    if not src.is_file():
        raise FileNotFoundError(f"Reference image not found: {src}")
    digest = hashlib.sha256(src.read_bytes()).hexdigest()[:8]
    safe_name = src.name.replace("\\", "_").replace("/", "_")
    staged_name = f"{digest}_{safe_name}"
    dest_dir = resolve_comfy_input_dir() / REFERENCE_STAGE_SUBDIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / staged_name
    if not dest.is_file():
        shutil.copyfile(src, dest)
    return f"{REFERENCE_STAGE_SUBDIR}/{staged_name}"


_REFERENCE_TITLE_HINTS = ("reference image", "ref sheet", "reference sheet", "start image")


def _reference_loader_ids(workflow: dict[str, Any]) -> list[str]:
    """Titled reference loaders first (in title order), then any remaining LoadImage nodes."""
    titled: list[str] = []
    untitled: list[str] = []
    for nid, node in workflow.items():
        if not isinstance(node, dict) or str(nid).startswith("_"):
            continue
        if str(node.get("class_type") or "") not in ("LoadImage", "ImageLoad"):
            continue
        meta = node.get("_meta") if isinstance(node.get("_meta"), dict) else {}
        title = str(meta.get("title") or "").lower()
        if any(hint in title for hint in _REFERENCE_TITLE_HINTS):
            titled.append(str(nid))
        else:
            untitled.append(str(nid))
    titled.sort(key=lambda nid: str((workflow[nid].get("_meta") or {}).get("title") or ""))
    return titled + untitled


def _inject_reference_images(
    workflow: dict[str, Any],
    names: str | list[str],
) -> dict[str, Any]:
    """Fill reference loaders with staged image names (one per loader, in order)."""
    name_list = [names] if isinstance(names, str) else list(names)
    if not name_list:
        return workflow
    for nid, name in zip(_reference_loader_ids(workflow), name_list):
        inputs = workflow[nid].get("inputs")
        if isinstance(inputs, dict):
            inputs["image"] = name
    return workflow

# Default when no profile/env override (see resolve_comparison_timeout_s).
DEFAULT_COMPARISON_TIMEOUT_S = 1800.0


def _clip_encode_node(node: dict[str, Any]) -> bool:
    if not isinstance(node, dict):
        return False
    inputs = node.get("inputs")
    if not isinstance(inputs, dict) or "text" not in inputs:
        return False
    class_type = str(node.get("class_type") or "")
    return "CLIP" in class_type or "Text" in class_type


_SAVE_VIDEO_CLASS_TYPES = frozenset({"SaveVideo", "VHS_VideoCombine"})


def _inject_filename_prefix(workflow: dict[str, Any], basename: str) -> dict[str, Any]:
    """Set Comfy SaveVideo (etc.) prefix to video/{basename} (no extension).

    A basename may carry forward-slash subfolders (burst runs sort clips into one
    folder per prompt); each part is sanitized and traversal parts are dropped.
    """
    parts = [
        part.replace("\\", "_").strip()
        for part in str(basename).split("/")
    ]
    safe = "/".join(p for p in parts if p and p not in (".", ".."))
    if not safe:
        return workflow
    prefix = f"video/{safe}"
    for node in workflow.values():
        if not isinstance(node, dict):
            continue
        if str(node.get("class_type") or "") not in _SAVE_VIDEO_CLASS_TYPES:
            continue
        inputs = node.get("inputs")
        if isinstance(inputs, dict):
            inputs["filename_prefix"] = prefix
    return workflow


def _inject_seed(workflow: dict[str, Any], seed: int) -> dict[str, Any]:
    """Apply run seed to sampler nodes (seed and noise_seed).

    Wan 2.2 T2V exports use KSamplerAdvanced with noise_seed, not seed. Dual-pass
    graphs often disable add_noise on the second pass; leave those noise_seed values
  untouched so continuation samplers keep working.
    """
    for node in workflow.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        if "seed" in inputs:
            inputs["seed"] = seed
        if "noise_seed" in inputs and inputs.get("add_noise") != "disable":
            inputs["noise_seed"] = seed
    return workflow


def _inject_prompt(workflow: dict[str, Any], prompt: str) -> dict[str, Any]:
    """Prefer a positive prompt node (title contains 'Positive'), else first CLIP text node."""
    positive_id: str | None = None
    fallback_id: str | None = None
    for nid, node in workflow.items():
        if nid.startswith("_") or not _clip_encode_node(node):
            continue
        meta = node.get("_meta") if isinstance(node.get("_meta"), dict) else {}
        title = str(meta.get("title") or "")
        if "positive" in title.lower():
            positive_id = str(nid)
            break
        if fallback_id is None:
            fallback_id = str(nid)
    target = positive_id or fallback_id
    if target is not None:
        node = workflow.get(target)
        if isinstance(node, dict):
            inputs = node.get("inputs")
            if isinstance(inputs, dict):
                inputs["text"] = prompt
                return workflow
    for node in workflow.values():
        if _clip_encode_node(node):
            node["inputs"]["text"] = prompt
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


def history_failure(history: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return the failing node details when Comfy history reports an error, else None.

    Comfy writes history entries for failed prompts too; the failure lives in
    ``status.status_str`` and an ``execution_error`` message inside ``status.messages``.
    """
    if not isinstance(history, dict):
        return None
    status = history.get("status")
    if not isinstance(status, dict):
        return None
    failure: dict[str, Any] | None = None
    for msg in status.get("messages") or []:
        if (
            isinstance(msg, list)
            and len(msg) >= 2
            and msg[0] == "execution_error"
            and isinstance(msg[1], dict)
        ):
            data = msg[1]
            failure = {
                "node_id": data.get("node_id"),
                "node_type": data.get("node_type"),
                "exception_type": data.get("exception_type"),
                "exception_message": data.get("exception_message"),
            }
    if status.get("status_str") == "error" or failure is not None:
        return failure or {"status_str": status.get("status_str")}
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
    gpu_tracker: Any | None = None,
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
            remaining = deadline - time.time()
            if remaining <= 0:
                break
            time.sleep(min(poll_s, remaining))
    raise TimeoutError(f"ComfyUI job {prompt_id} did not finish within {timeout_s}s")


def execute_workflow(
    workflow: dict[str, Any],
    prompt: str,
    *,
    seed: int | None = None,
    comfy_url: str | None = None,
    timeout_s: float = 120.0,
    poll_s: float = 2.0,
    track_gpu_peak: bool = False,
    output_basename: str | None = None,
) -> dict[str, Any]:
    from film_pipeline.gpu_monitor import GpuMemoryPeakTracker
    from film_pipeline.workflow_metadata import extract_workflow_run_metadata

    settings = get_settings()
    base = comfy_url or settings.comfyui_url
    t0 = time.time()
    workflow_copy = dict(workflow)
    run_meta = extract_workflow_run_metadata(workflow_copy)
    workflow_copy = _inject_prompt(workflow_copy, prompt)
    if output_basename:
        workflow_copy = _inject_filename_prefix(workflow_copy, output_basename)
    if seed is not None:
        workflow_copy = _inject_seed(workflow_copy, seed)

    tracker: GpuMemoryPeakTracker | None = None
    if track_gpu_peak:
        tracker = GpuMemoryPeakTracker()
        tracker.start()
    from film_pipeline import comfy_pool

    submitted = False
    try:
        queued = queue_prompt(workflow_copy, base_url=base)
        comfy_pool.note_comfy_url_queued(base)
        submitted = True
        prompt_id = queued.get("prompt_id")
        history = wait_for_history(
            prompt_id, base_url=base, timeout_s=timeout_s, poll_s=poll_s
        )
    except Exception:
        if not submitted:
            comfy_pool.abort_comfy_url_assignment(base)
        raise
    finally:
        if tracker is not None:
            tracker.stop()

    wall = time.time() - t0
    output_path = best_effort_output_path(history)
    result: dict[str, Any] = {
        "prompt_id": prompt_id,
        "history": history,
        "wall_seconds": wall,
        "output_path": output_path,
        "comfyui_url": base,
        "run_metadata": run_meta,
    }
    if tracker is not None and tracker.peak_mb is not None:
        result["vram_peak_mb"] = tracker.peak_mb
    if output_basename:
        result["output_basename"] = output_basename
    return result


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
    timeout_s: float | None = None,
    poll_s: float | None = None,
    output_basename: str | None = None,
) -> dict[str, Any]:
    from film_pipeline.prompting import effective_variant_id

    resolved_timeout = resolve_comparison_timeout_s(
        host_profile=host_profile, override=timeout_s
    )
    resolved_poll = resolve_comparison_poll_s(host_profile=host_profile, override=poll_s)
    path = workflow_path_for_candidate(candidate_id)
    workflow = load_workflow_path(path)
    result = execute_workflow(
        workflow,
        prompt,
        seed=seed,
        comfy_url=comfy_url,
        timeout_s=resolved_timeout,
        poll_s=resolved_poll,
        track_gpu_peak=True,
        output_basename=output_basename,
    )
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
    if result.get("output_basename"):
        emit_extra["output_basename"] = result["output_basename"]
    emit_extra.update(result.get("run_metadata") or {})

    vram_peak = result.get("vram_peak_mb")
    emit_result = emit_model_comparison(
        candidate_id=candidate_id,
        host_profile=host_profile,
        tier=tier,
        gpu_seconds=wall,
        wall_seconds=wall,
        vram_peak_mb=vram_peak,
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
        "comfyui_url": result["comfyui_url"],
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


def fetch_system_stats(base_url: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    base = (base_url or settings.comfyui_url).rstrip("/")
    with httpx.Client(timeout=10.0) as client:
        resp = client.get(f"{base}/system_stats")
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, dict) else {}


def fetch_queue_status(base_url: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    base = (base_url or settings.comfyui_url).rstrip("/")
    with httpx.Client(timeout=10.0) as client:
        resp = client.get(f"{base}/queue")
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, dict) else {}


def post_interrupt(base_url: str | None = None) -> bool:
    """Ask Comfy to abandon the prompt it is executing. True when Comfy accepted."""
    settings = get_settings()
    base = (base_url or settings.comfyui_url).rstrip("/")
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(f"{base}/interrupt")
            return resp.status_code < 400
    except httpx.HTTPError:
        return False


def post_free_memory(base_url: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    base = (base_url or settings.comfyui_url).rstrip("/")
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(f"{base}/free", json={"unload_models": True, "free_memory": True})
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, dict) else {}


_TAIL_TITLE_HINTS = ("tail", "referencevideo", "reference video", "start image", "input video")
_TAIL_CLASS_TYPES = frozenset(
    {
        "LoadImage",
        "LoadVideo",
        "VHS_LoadVideo",
        "VHS_LoadVideoPath",
        "ImageLoad",
    }
)


def _inject_tail_media(workflow: dict[str, Any], media_path: str, *, prefer_video: bool) -> dict[str, Any]:
    """Wire chain tail path into the first matching loader node."""
    path = str(media_path)
    chosen_id: str | None = None
    for nid, node in workflow.items():
        if not isinstance(node, dict) or nid.startswith("_"):
            continue
        meta = node.get("_meta") if isinstance(node.get("_meta"), dict) else {}
        title = str(meta.get("title") or "").lower()
        class_type = str(node.get("class_type") or "")
        if any(h in title for h in _TAIL_TITLE_HINTS) or class_type in _TAIL_CLASS_TYPES:
            chosen_id = str(nid)
            break
    if chosen_id is None:
        for nid, node in workflow.items():
            if not isinstance(node, dict):
                continue
            if str(node.get("class_type") or "") in _TAIL_CLASS_TYPES:
                chosen_id = str(nid)
                break
    if chosen_id is None:
        return workflow
    node = workflow[chosen_id]
    if not isinstance(node, dict):
        return workflow
    inputs = node.get("inputs")
    if not isinstance(inputs, dict):
        return workflow
    if "video" in inputs or prefer_video:
        if "video" in inputs:
            inputs["video"] = path
        elif "file" in inputs:
            inputs["file"] = path
        else:
            inputs["image"] = path
    else:
        inputs["image"] = path
    return workflow


def generate_for_candidate_with_workflow(
    candidate_id: str,
    workflow: dict[str, Any],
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
    timeout_s: float | None = None,
    poll_s: float | None = None,
    output_basename: str | None = None,
    emit_extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from film_pipeline.prompting import effective_variant_id

    resolved_timeout = resolve_comparison_timeout_s(
        host_profile=host_profile, override=timeout_s
    )
    resolved_poll = resolve_comparison_poll_s(host_profile=host_profile, override=poll_s)
    workflow_copy = json.loads(json.dumps(workflow))
    result = execute_workflow(
        workflow_copy,
        prompt,
        seed=seed,
        comfy_url=comfy_url,
        timeout_s=resolved_timeout,
        poll_s=resolved_poll,
        track_gpu_peak=True,
        output_basename=output_basename,
    )
    wall = float(result["wall_seconds"])
    variant = effective_variant_id(prompting_variant)
    failure = history_failure(result.get("history"))
    extra: dict[str, Any] = {
        "comfy_prompt_id": result["prompt_id"],
        "comfyui_url": result["comfyui_url"],
        "prompt_set_id": prompt_set_id,
        "prompt_id": prompt_id,
        "seed": seed,
        "comparison_job_id": comparison_job_id,
    }
    if result.get("output_path"):
        extra["output_path"] = result["output_path"]
    if result.get("output_basename"):
        extra["output_basename"] = result["output_basename"]
    extra.update(result.get("run_metadata") or {})
    extra["comfy_status"] = "error" if failure is not None else "success"
    if failure is not None:
        extra["comfy_error"] = failure
    if emit_extra:
        extra.update(emit_extra)

    vram_peak = result.get("vram_peak_mb")
    emit_result = emit_model_comparison(
        candidate_id=candidate_id,
        host_profile=host_profile,
        tier=tier,
        gpu_seconds=wall,
        wall_seconds=wall,
        vram_peak_mb=vram_peak,
        outcome="error" if failure is not None else "ok",
        extra=extra,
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
        "comfyui_url": result["comfyui_url"],
        "comfy_status": "error" if failure is not None else "success",
        "comfy_error": failure,
    }
