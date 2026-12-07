from __future__ import annotations

import csv
import io
import json
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Iterable

import httpx
import yaml

from film_pipeline import comfy_client
from film_pipeline.comfy_pool import (
    abort_comfy_url_assignment,
    admission_gate_for_profile,
    comparison_worker_count,
    estimate_job_gb,
    comfy_preflight_ok,
    resolve_comfy_url,
    url_lock,
)
from film_pipeline.ledger import emit_model_comparison
from film_pipeline.profiles import (
    candidate_report_tier,
    candidates_for_profile,
    comfy_instances_for_profile,
    resolve_admission_config,
    resolve_comparison_parallelism,
)
from film_pipeline.prompting import effective_variant_id
from film_pipeline.reporting import _combined_rubric_rows, _event_field
from film_pipeline.settings import repo_root

try:
    from film_pipeline import jobs as _jobs_module
except ImportError:  # pragma: no cover
    _jobs_module = None

COMPARISON_CONFIG = "config/comparison-prompts.yaml"
CUSTOM_QUEUE_SET_ID = "custom_queue"

PROMPT_SET_FILENAME_ALIASES: dict[str, str] = {
    "smoke_one": "smoke",
}


def _filename_prompt_set_slug(prompt_set_id: str | None) -> str:
    if not prompt_set_id:
        return "run"
    return PROMPT_SET_FILENAME_ALIASES.get(prompt_set_id, prompt_set_id)


def comparison_output_basename(
    candidate_id: str,
    prompt_set_id: str | None,
    run_index: int,
) -> str:
    slug = _filename_prompt_set_slug(prompt_set_id)
    return f"{candidate_id}_{slug}_{run_index}"


COMPARISON_EXPORT_FIELDS = [
    "recorded_at",
    "host_profile",
    "candidate_id",
    "tier",
    "prompt_set_id",
    "prompt_id",
    "prompting_variant",
    "seed",
    "wall_seconds",
    "gpu_seconds",
    "vram_peak_mb",
    "clip_length_s",
    "resolution",
    "outcome",
    "output_path",
    "output_basename",
    "mean_rubric",
    "event_id",
    "comparison_job_id",
]


class ComfyUnavailableError(RuntimeError):
    pass


def _config_path(config_dir: Path | None = None) -> Path:
    return (config_dir or repo_root()) / COMPARISON_CONFIG


def load_comparison_config(config_dir: Path | None = None) -> dict[str, Any]:
    path = _config_path(config_dir)
    if not path.is_file():
        return {"default_set_id": "smoke_one", "sets": {}}
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return {
        "default_set_id": str(data.get("default_set_id") or "smoke_one"),
        "sets": dict(data.get("sets") or {}),
    }


def list_prompt_sets(config_dir: Path | None = None) -> list[dict[str, Any]]:
    cfg = load_comparison_config(config_dir)
    out: list[dict[str, Any]] = []
    for set_id, block in cfg["sets"].items():
        prompts = block.get("prompts") or []
        run_count = 0
        for p in prompts:
            seeds = p.get("seeds") or [None]
            run_count += len(seeds)
        out.append(
            {
                "id": set_id,
                "label": block.get("label") or set_id,
                "prompt_count": len(prompts),
                "runs_per_candidate": run_count,
            }
        )
    return out


def _resolve_prompt_set(prompt_set_id: str | None, config_dir: Path | None = None) -> tuple[str, list[dict[str, Any]]]:
    cfg = load_comparison_config(config_dir)
    set_id = prompt_set_id or cfg["default_set_id"]
    block = cfg["sets"].get(set_id)
    if not block:
        raise ValueError(f"Unknown prompt set: {set_id!r}")
    prompts: list[dict[str, Any]] = []
    for entry in block.get("prompts") or []:
        pid = str(entry.get("id") or "prompt")
        text = str(entry.get("text") or "").strip()
        if not text:
            continue
        seeds_raw = entry.get("seeds")
        seeds = [int(s) for s in seeds_raw] if seeds_raw else [None]
        variant_raw = entry.get("prompting_variant")
        prompting_variant = str(variant_raw).strip() if variant_raw else None
        prompts.append(
            {
                "id": pid,
                "text": text,
                "seeds": seeds,
                "prompting_variant": prompting_variant,
            }
        )
    if not prompts:
        raise ValueError(f"Prompt set {set_id!r} has no prompts")
    return set_id, prompts


def _validate_candidates(profile: str, candidate_ids: list[str]) -> None:
    allowed = {c.id for c in candidates_for_profile(profile)}
    unknown = [c for c in candidate_ids if c not in allowed]
    if unknown:
        raise ValueError(
            f"Candidate(s) not allowed for profile {profile!r}: {unknown}. Allowed: {sorted(allowed)}"
        )


def _variant_for_prompt(
    prompt_entry: dict[str, Any],
    batch_variant: str | None,
) -> str | None:
    per_prompt = prompt_entry.get("prompting_variant")
    if per_prompt:
        return effective_variant_id(str(per_prompt))
    return effective_variant_id(batch_variant)


def _job_progress(comparison_job_id: str | None, current: int, total: int) -> None:
    if not comparison_job_id or not _jobs_module:
        return
    _jobs_module.update_job(
        comparison_job_id,
        progress={"current": current, "total": total},
    )


def _expand_prompt_runs(
    prompts: list[dict[str, Any]],
    *,
    iterations: int = 1,
    base_seed: int = 101,
) -> list[dict[str, Any]]:
    """Expand prompt list with iteration seeds (base_seed + iteration index)."""
    if iterations < 1:
        raise ValueError("iterations must be >= 1")
    expanded: list[dict[str, Any]] = []
    for prompt_entry in prompts:
        for iteration in range(iterations):
            expanded.append(
                {
                    **prompt_entry,
                    "seed": int(base_seed) + iteration,
                    "iteration": iteration + 1,
                }
            )
    return expanded


def _build_comparison_plan(
    *,
    candidate_ids: list[str],
    prompts: list[dict[str, Any]],
    prompting_variant: str | None,
) -> list[tuple[str, dict[str, Any], int | None, str | None, int]]:
    plan: list[tuple[str, dict[str, Any], int | None, str | None, int]] = []
    run_index = 0
    for candidate_id in candidate_ids:
        for prompt_entry in prompts:
            seeds = prompt_entry.get("seeds")
            if seeds is not None:
                seed_list = seeds
            elif "seed" in prompt_entry:
                seed_list = [prompt_entry["seed"]]
            else:
                seed_list = [None]
            variant = _variant_for_prompt(prompt_entry, prompting_variant)
            for seed in seed_list:
                plan.append((candidate_id, prompt_entry, seed, variant, run_index))
                run_index += 1
    return plan


def _execute_comparison_task(
    *,
    profile: str,
    set_id: str,
    candidate_id: str,
    prompt_entry: dict[str, Any],
    seed: int | None,
    variant: str | None,
    basename_index: int,
    comparison_job_id: str | None,
    config_dir: Path | None,
    gate: Any,
    url_strategy: str,
) -> dict[str, Any]:
    tier_label = candidate_report_tier(candidate_id, config_dir)
    basename = comparison_output_basename(candidate_id, set_id, basename_index)
    estimate_gb = estimate_job_gb(profile, candidate_id)
    token: str | None = None
    comfy_url: str | None = None
    if gate is not None:
        token = gate.acquire(estimate_gb)
    try:
        comfy_url = resolve_comfy_url(profile, candidate_id, strategy=url_strategy)  # type: ignore[arg-type]
        with url_lock(comfy_url):
            result = comfy_client.generate_for_candidate(
                candidate_id,
                prompt_entry["text"],
                seed=seed,
                host_profile=profile,
                tier=tier_label,
                prompt_set_id=set_id,
                prompt_id=prompt_entry["id"],
                comparison_job_id=comparison_job_id,
                prompting_variant=variant,
                output_basename=basename,
                comfy_url=comfy_url,
            )
    except (
        FileNotFoundError,
        TimeoutError,
        httpx.HTTPError,
        json.JSONDecodeError,
        RuntimeError,
        OSError,
        ValueError,
    ):
        if comfy_url:
            abort_comfy_url_assignment(comfy_url)
        raise
    finally:
        if gate is not None and token is not None:
            gate.release(token)
    return {
        "ok": True,
        "candidate_id": candidate_id,
        "prompt_id": prompt_entry["id"],
        "seed": seed,
        "iteration": prompt_entry.get("iteration"),
        "wall_seconds": result.get("wall_seconds"),
        "output_path": result.get("output_path"),
        "event_id": result.get("event_id"),
        "prompting_variant": variant,
        "comfyui_url": result.get("comfyui_url") or comfy_url,
    }


def _run_comparison_loop(
    *,
    profile: str,
    candidate_ids: list[str],
    set_id: str,
    prompts: list[dict[str, Any]],
    comparison_job_id: str | None,
    prompting_variant: str | None,
    config_dir: Path | None,
    url_strategy: str = "fixed",
) -> list[dict[str, Any]]:
    plan = _build_comparison_plan(
        candidate_ids=candidate_ids,
        prompts=prompts,
        prompting_variant=prompting_variant,
    )
    total = len(plan)
    if total == 0:
        return []

    workers = comparison_worker_count(profile)
    gate = admission_gate_for_profile(profile)
    progress_lock = threading.Lock()
    completed = 0

    def _one(
        item: tuple[str, dict[str, Any], int | None, str | None, int],
    ) -> tuple[int, dict[str, Any]]:
        nonlocal completed
        candidate_id, prompt_entry, seed, variant, basename_index = item
        try:
            run = _execute_comparison_task(
                profile=profile,
                set_id=set_id,
                candidate_id=candidate_id,
                prompt_entry=prompt_entry,
                seed=seed,
                variant=variant,
                basename_index=basename_index,
                comparison_job_id=comparison_job_id,
                config_dir=config_dir,
                gate=gate,
                url_strategy=url_strategy,
            )
        except (FileNotFoundError, TimeoutError, httpx.HTTPError, json.JSONDecodeError) as exc:
            tier_label = candidate_report_tier(candidate_id, config_dir)
            emit_model_comparison(
                candidate_id=candidate_id,
                host_profile=profile,
                tier=tier_label,
                outcome="failed",
                extra={
                    "prompt_set_id": set_id,
                    "prompt_id": prompt_entry["id"],
                    "seed": seed,
                    "comparison_job_id": comparison_job_id,
                    "error": str(exc),
                },
                scene_id=prompt_entry["id"],
                condition="comparison",
                prompting_variant=variant,
            )
            run = {
                "ok": False,
                "candidate_id": candidate_id,
                "prompt_id": prompt_entry["id"],
                "seed": seed,
                "iteration": prompt_entry.get("iteration"),
                "error": str(exc),
                "prompting_variant": variant,
            }
        with progress_lock:
            completed += 1
            _job_progress(comparison_job_id, completed, total)
        return basename_index, run

    indexed: list[tuple[int, dict[str, Any]]] = []
    if workers <= 1:
        for item in plan:
            indexed.append(_one(item))
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_one, item) for item in plan]
            for fut in as_completed(futures):
                indexed.append(fut.result())

    indexed.sort(key=lambda pair: pair[0])
    return [run for _, run in indexed]


def comparison_execution_meta(profile: str) -> dict[str, Any]:
    return {
        "comparison_parallelism": resolve_comparison_parallelism(profile),
        "comfy_instances": [
            {"url": i.url, "candidates": list(i.candidates)}
            for i in comfy_instances_for_profile(profile)
        ],
        "admission": (
            resolve_admission_config(profile).__dict__
            if resolve_admission_config(profile)
            else None
        ),
    }


def run_comparison_batch(
    *,
    profile: str,
    candidate_ids: list[str],
    prompt_set_id: str | None = None,
    comparison_job_id: str | None = None,
    prompting_variant: str | None = None,
    config_dir: Path | None = None,
) -> dict[str, Any]:
    if not candidate_ids:
        raise ValueError("candidate_ids must not be empty")
    _validate_candidates(profile, candidate_ids)
    if not comfy_preflight_ok(profile, candidate_ids):
        raise ComfyUnavailableError("ComfyUI is not reachable; set COMFYUI_URL and start ComfyUI")

    set_id, prompts = _resolve_prompt_set(prompt_set_id, config_dir)
    runs = _run_comparison_loop(
        profile=profile,
        candidate_ids=candidate_ids,
        set_id=set_id,
        prompts=prompts,
        comparison_job_id=comparison_job_id,
        prompting_variant=prompting_variant,
        config_dir=config_dir,
    )

    ok_count = sum(1 for r in runs if r.get("ok"))
    return {
        "profile": profile,
        "prompt_set_id": set_id,
        "comparison_job_id": comparison_job_id,
        "execution": comparison_execution_meta(profile),
        "runs": runs,
        "totals": {"attempted": len(runs), "ok": ok_count, "failed": len(runs) - ok_count},
    }


def run_custom_queue_batch(
    *,
    profile: str,
    candidate_ids: list[str],
    prompt_texts: list[str],
    iterations: int = 1,
    base_seed: int = 101,
    comparison_job_id: str | None = None,
    prompting_variant: str | None = None,
    config_dir: Path | None = None,
) -> dict[str, Any]:
    if not candidate_ids:
        raise ValueError("candidate_ids must not be empty")
    cleaned = [str(t).strip() for t in prompt_texts if str(t).strip()]
    if not cleaned:
        raise ValueError("At least one prompt line is required")
    _validate_candidates(profile, candidate_ids)
    if not comfy_preflight_ok(profile, candidate_ids):
        raise ComfyUnavailableError("ComfyUI is not reachable; set COMFYUI_URL and start ComfyUI")

    base_prompts: list[dict[str, Any]] = []
    for i, text in enumerate(cleaned):
        base_prompts.append({"id": f"queue_{i}", "text": text, "seeds": None})
    prompts = _expand_prompt_runs(base_prompts, iterations=iterations, base_seed=base_seed)
    runs = _run_comparison_loop(
        profile=profile,
        candidate_ids=candidate_ids,
        set_id=CUSTOM_QUEUE_SET_ID,
        prompts=prompts,
        comparison_job_id=comparison_job_id,
        prompting_variant=prompting_variant,
        config_dir=config_dir,
    )
    ok_count = sum(1 for r in runs if r.get("ok"))
    return {
        "profile": profile,
        "prompt_set_id": CUSTOM_QUEUE_SET_ID,
        "comparison_job_id": comparison_job_id,
        "iterations": iterations,
        "base_seed": base_seed,
        "prompt_count": len(cleaned),
        "execution": comparison_execution_meta(profile),
        "runs": runs,
        "totals": {"attempted": len(runs), "ok": ok_count, "failed": len(runs) - ok_count},
    }


def _mean_rubric_for_comparison_event(
    comparison_event_id: str | None,
    scene_id: str | None,
    rubric_rows: list[dict[str, Any]],
) -> float | None:
    if comparison_event_id:
        scores = [
            float(r["score"])
            for r in rubric_rows
            if str(r.get("comparison_event_id") or "") == comparison_event_id
        ]
        if scores:
            return round(sum(scores) / len(scores), 3)
    if not scene_id:
        return None
    scores = [
        float(r["score"])
        for r in rubric_rows
        if str(r.get("scene_id") or "") == scene_id and not str(r.get("comparison_event_id") or "").strip()
    ]
    if not scores:
        return None
    return round(sum(scores) / len(scores), 3)


def comparison_result_rows(
    events: Iterable[dict[str, Any]],
    *,
    csv_path: Path | None = None,
) -> list[dict[str, Any]]:
    ev = [dict(e) for e in events]
    rubric = _combined_rubric_rows(ev, csv_path)
    rows: list[dict[str, Any]] = []
    for e in ev:
        if e.get("event_type") != "model_comparison":
            continue
        scene_id = _event_field(e, "scene_id") or _event_field(e, "prompt_id")
        event_id = str(e.get("event_id") or "")
        variant = _event_field(e, "prompting_variant")
        rows.append(
            {
                "recorded_at": e.get("recorded_at") or e.get("client_timestamp"),
                "host_profile": e.get("host_profile"),
                "candidate_id": _event_field(e, "model_candidate") or e.get("model"),
                "tier": e.get("tier"),
                "prompt_set_id": _event_field(e, "prompt_set_id"),
                "prompt_id": _event_field(e, "prompt_id"),
                "prompting_variant": variant,
                "seed": _event_field(e, "seed"),
                "wall_seconds": e.get("wall_seconds"),
                "gpu_seconds": e.get("gpu_seconds"),
                "vram_peak_mb": e.get("vram_peak_mb"),
                "clip_length_s": _event_field(e, "clip_length_s"),
                "resolution": _event_field(e, "resolution"),
                "output_path": _event_field(e, "output_path"),
                "output_basename": _event_field(e, "output_basename"),
                "outcome": e.get("outcome"),
                "comparison_job_id": _event_field(e, "comparison_job_id"),
                "event_id": event_id,
                "scene_id": scene_id,
                "mean_rubric": _mean_rubric_for_comparison_event(event_id, str(scene_id) if scene_id else None, rubric),
            }
        )
    return rows


def comparison_export_csv(
    events: Iterable[dict[str, Any]],
    *,
    csv_path: Path | None = None,
) -> str:
    rows = comparison_result_rows(events, csv_path=csv_path)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=COMPARISON_EXPORT_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buf.getvalue()
