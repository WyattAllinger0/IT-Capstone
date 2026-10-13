from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

import httpx
import yaml

from film_pipeline import comfy_client
from film_pipeline.ledger import emit_model_comparison
from film_pipeline.profiles import candidate_report_tier, candidates_for_profile
from film_pipeline.reporting import _combined_rubric_rows, _event_field
from film_pipeline.settings import repo_root

COMPARISON_CONFIG = "config/comparison-prompts.yaml"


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
        prompts.append({"id": pid, "text": text, "seeds": seeds})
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
    if not comfy_client.ping():
        raise ComfyUnavailableError("ComfyUI is not reachable; set COMFYUI_URL and start ComfyUI")

    set_id, prompts = _resolve_prompt_set(prompt_set_id, config_dir)
    runs: list[dict[str, Any]] = []
    for candidate_id in candidate_ids:
        tier_label = candidate_report_tier(candidate_id, config_dir)
        for prompt_entry in prompts:
            for seed in prompt_entry["seeds"]:
                try:
                    result = comfy_client.generate_for_candidate(
                        candidate_id,
                        prompt_entry["text"],
                        seed=seed,
                        host_profile=profile,
                        tier=tier_label,
                        prompt_set_id=set_id,
                        prompt_id=prompt_entry["id"],
                        comparison_job_id=comparison_job_id,
                        prompting_variant=prompting_variant,
                    )
                    runs.append(
                        {
                            "ok": True,
                            "candidate_id": candidate_id,
                            "prompt_id": prompt_entry["id"],
                            "seed": seed,
                            "wall_seconds": result.get("wall_seconds"),
                            "output_path": result.get("output_path"),
                            "event_id": result.get("event_id"),
                        }
                    )
                except (FileNotFoundError, TimeoutError, httpx.HTTPError, json.JSONDecodeError) as exc:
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
                        prompting_variant=prompting_variant,
                    )
                    runs.append(
                        {
                            "ok": False,
                            "candidate_id": candidate_id,
                            "prompt_id": prompt_entry["id"],
                            "seed": seed,
                            "error": str(exc),
                        }
                    )

    ok_count = sum(1 for r in runs if r.get("ok"))
    return {
        "profile": profile,
        "prompt_set_id": set_id,
        "comparison_job_id": comparison_job_id,
        "runs": runs,
        "totals": {"attempted": len(runs), "ok": ok_count, "failed": len(runs) - ok_count},
    }


def _mean_rubric_for_scene(
    scene_id: str | None,
    rubric_rows: list[dict[str, Any]],
) -> float | None:
    if not scene_id:
        return None
    scores = [float(r["score"]) for r in rubric_rows if str(r.get("scene_id") or "") == scene_id]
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
        rows.append(
            {
                "recorded_at": e.get("recorded_at") or e.get("client_timestamp"),
                "candidate_id": _event_field(e, "model_candidate") or e.get("model"),
                "tier": e.get("tier"),
                "prompt_set_id": _event_field(e, "prompt_set_id"),
                "prompt_id": _event_field(e, "prompt_id"),
                "seed": _event_field(e, "seed"),
                "wall_seconds": e.get("wall_seconds"),
                "gpu_seconds": e.get("gpu_seconds"),
                "outcome": e.get("outcome"),
                "comparison_job_id": _event_field(e, "comparison_job_id"),
                "event_id": e.get("event_id"),
                "mean_rubric": _mean_rubric_for_scene(str(scene_id) if scene_id else None, rubric),
            }
        )
    return rows
