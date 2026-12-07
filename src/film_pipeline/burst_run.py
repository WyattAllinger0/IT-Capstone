"""Burst mode: loop a prompt queue in parallel until the operator stops it.

Every clip for prompt N lands in that prompt's own folder so the team can sort
takes side by side. Unlike a comparison batch, the task list is never built
upfront: the dispatcher keeps the pool full and asks for the next task only when
a worker frees up, so a stop takes effect at the next clip boundary.
"""

from __future__ import annotations

import json
import re
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Literal

import httpx

from film_pipeline import comfy_client
from film_pipeline.comfy_client import (
    _inject_reference_images,
    load_workflow_path,
    resolve_comfy_output_path,
    stage_reference_image,
)
from film_pipeline.comfy_pool import (
    abort_comfy_url_assignment,
    admission_gate_for_profile,
    comparison_worker_count,
    comfy_preflight_ok,
    estimate_job_gb,
    resolve_comfy_url,
    url_lock,
)
from film_pipeline.profiles import (
    candidate_report_tier,
    candidates_for_profile,
    comfy_instances_for_profile,
    workflow_path_for_candidate,
)
from film_pipeline.segment_manifest import projects_root
from film_pipeline.settings import get_settings, repo_root

BURST_PROMPT_SET_ID = "burst_run"
BURSTS_DIRNAME = "bursts"
MAX_CONSECUTIVE_FAILURES = 6

StopMode = Literal["drain", "interrupt"]

_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class BurstRunError(ValueError):
    """Invalid burst run parameters."""


def bursts_root() -> Path:
    return projects_root() / BURSTS_DIRNAME


def validate_run_slug(run_slug: str) -> None:
    if not _SLUG_RE.match(run_slug) or ".." in run_slug:
        raise BurstRunError(f"invalid run slug: {run_slug!r}")


def slugify(text: str, *, max_len: int = 32) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return cleaned[:max_len].strip("-") or "prompt"


def default_run_slug(display_name: str | None = None) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if display_name and display_name.strip():
        return f"{slugify(display_name, max_len=24)}_{stamp}"
    return f"burst_{stamp}"


def build_prompt_specs(prompt_texts: list[str]) -> list[dict[str, Any]]:
    """One spec per prompt line, carrying its folder name and stable id."""
    cleaned = [str(t).strip() for t in prompt_texts if str(t).strip()]
    if not cleaned:
        raise BurstRunError("At least one prompt line is required")
    specs: list[dict[str, Any]] = []
    for index, text in enumerate(cleaned):
        label = f"p{index + 1:02d}"
        specs.append(
            {
                "index": index,
                "label": label,
                "id": f"burst_{label}",
                "text": text,
                "folder": f"{label}_{slugify(text)}",
            }
        )
    return specs


def clip_basename(run_slug: str, spec: dict[str, Any], iteration: int, seed: int) -> str:
    """Comfy filename prefix (minus the leading video/) — keeps clips in prompt folders."""
    name = f"{run_slug}_{spec['label']}_i{iteration:04d}_s{seed}"
    return f"{run_slug}/{spec['folder']}/{name}"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")


def _append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, default=str) + "\n")


def burst_conditioning_mode(candidate_id: str) -> str:
    """t2v: prompt only. i2v_ref: optional reference still via wan22_14b_i2v workflow."""
    return "i2v_ref" if candidate_id.endswith("_i2v") else "t2v"


def validate_candidate(profile: str, candidate_id: str) -> None:
    allowed = {c.id for c in candidates_for_profile(profile)}
    if candidate_id not in allowed:
        raise BurstRunError(
            f"Candidate {candidate_id!r} not allowed for profile {profile!r}. "
            f"Allowed: {sorted(allowed)}"
        )


def _pool_urls(profile: str, candidate_id: str) -> list[str]:
    urls = [
        inst.url.rstrip("/")
        for inst in comfy_instances_for_profile(profile)
        if candidate_id in inst.candidates
    ]
    if urls:
        return urls
    return [get_settings().comfyui_url.rstrip("/")]


def _stage_references(
    reference_image: str | Path | None,
    per_prompt_reference_images: dict[int, str] | None,
    specs: list[dict[str, Any]],
) -> tuple[str | None, dict[int, str]]:
    """Copy stills into Comfy's input tree once; map prompt index to staged name."""
    default_name = stage_reference_image(reference_image) if reference_image else None
    per_prompt: dict[int, str] = {}
    known = {spec["index"] for spec in specs}
    for raw_index, path in (per_prompt_reference_images or {}).items():
        index = int(raw_index)
        if index not in known:
            raise BurstRunError(
                f"Reference override for prompt index {index} but only {len(known)} prompts given"
            )
        if not str(path).strip():
            continue
        per_prompt[index] = stage_reference_image(path)
    return default_name, per_prompt


def _iteration_tasks(specs: list[dict[str, Any]]) -> Iterator[tuple[int, dict[str, Any]]]:
    """Round-robin by iteration: every prompt gets take N before any gets take N+1."""
    iteration = 1
    while True:
        for spec in specs:
            yield iteration, spec
        iteration += 1


def run_burst_loop(
    *,
    profile: str,
    candidate_id: str,
    prompt_texts: list[str],
    reference_image: str | Path | None = None,
    per_prompt_reference_images: dict[int, str] | None = None,
    base_seed: int = 101,
    max_iterations: int | None = None,
    max_clips: int | None = None,
    run_slug: str | None = None,
    display_name: str | None = None,
    job_id: str | None = None,
    stop_event: threading.Event | None = None,
    stop_mode: StopMode = "drain",
) -> dict[str, Any]:
    from film_pipeline import jobs as jobs_module

    if max_iterations is not None and max_iterations < 1:
        raise BurstRunError("max_iterations must be >= 1 when set")
    if max_clips is not None and max_clips < 1:
        raise BurstRunError("max_clips must be >= 1 when set")
    if stop_mode not in ("drain", "interrupt"):
        raise BurstRunError("stop_mode must be drain or interrupt")

    specs = build_prompt_specs(prompt_texts)
    validate_candidate(profile, candidate_id)
    if not comfy_preflight_ok(profile, [candidate_id]):
        from film_pipeline.comparison import ComfyUnavailableError

        raise ComfyUnavailableError(
            "ComfyUI is not reachable; set COMFYUI_URL and start ComfyUI"
        )

    slug = run_slug or default_run_slug(display_name)
    validate_run_slug(slug)
    run_dir = bursts_root() / slug
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_file = run_dir / "manifest.json"

    conditioning = burst_conditioning_mode(candidate_id)
    if conditioning == "t2v" and (
        reference_image or per_prompt_reference_images
    ):
        default_ref, per_prompt_refs = None, {}
        reference_ignored = True
    else:
        reference_ignored = False
        default_ref, per_prompt_refs = _stage_references(
            reference_image, per_prompt_reference_images, specs
        )

    workflow_path = workflow_path_for_candidate(candidate_id)
    base_workflow = load_workflow_path(workflow_path)
    reference_loaders = (
        len(comfy_client._reference_loader_ids(base_workflow))
        if conditioning == "i2v_ref"
        else 0
    )
    try:
        workflow_rel = str(workflow_path.relative_to(repo_root()))
    except ValueError:
        workflow_rel = str(workflow_path)

    tier_label = candidate_report_tier(candidate_id)
    gate = admission_gate_for_profile(profile)
    workers = comparison_worker_count(profile)
    stop = stop_event if stop_event is not None else threading.Event()
    started_at = time.time()

    _write_json(
        run_dir / "prompts.json",
        {
            "run_slug": slug,
            "prompts": [
                {k: spec[k] for k in ("index", "label", "text", "folder")} for spec in specs
            ],
        },
    )

    manifest: dict[str, Any] = {
        "run_slug": slug,
        "display_name": (display_name or "").strip() or None,
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
        "job_id": job_id,
        "profile": profile,
        "candidate_id": candidate_id,
        "conditioning": conditioning,
        "reference_ignored": reference_ignored,
        "workflow": workflow_rel,
        "base_seed": base_seed,
        "workers": workers,
        "max_iterations": max_iterations,
        "max_clips": max_clips,
        "stop_mode": stop_mode,
        "reference_image": str(reference_image) if reference_image else None,
        "reference_image_staged": default_ref,
        "per_prompt_reference_images_staged": {str(k): v for k, v in per_prompt_refs.items()},
        "reference_loaders": reference_loaders,
        "status": "running",
        "stop_reason": None,
        "last_error": None,
        "consecutive_failures": 0,
        "clip_output_root": f"video/{slug}",
        "prompts": [
            {
                "index": spec["index"],
                "label": spec["label"],
                "text": spec["text"],
                "folder": spec["folder"],
                "clips_ok": 0,
                "clips_failed": 0,
            }
            for spec in specs
        ],
        "totals": {
            "attempted": 0,
            "clips_ok": 0,
            "clips_failed": 0,
            "iterations_started": 0,
            "iterations_completed": 0,
        },
        "in_flight": 0,
        "elapsed_s": 0.0,
        "clips_per_hour": 0.0,
    }

    state_lock = threading.Lock()
    consecutive_failures = 0
    submitted = 0
    completed_per_iteration: dict[int, int] = {}
    stop_reason: str | None = None

    def _flush(in_flight_count: int) -> None:
        elapsed = max(time.time() - started_at, 1e-6)
        manifest["updated_at"] = _now_iso()
        manifest["in_flight"] = in_flight_count
        manifest["elapsed_s"] = round(elapsed, 2)
        manifest["consecutive_failures"] = consecutive_failures
        manifest["clips_per_hour"] = round(
            manifest["totals"]["clips_ok"] * 3600.0 / elapsed, 2
        )
        _write_json(manifest_file, manifest)
        if job_id:
            jobs_module.update_job(
                job_id,
                progress={
                    "run_slug": slug,
                    "clips_ok": manifest["totals"]["clips_ok"],
                    "clips_failed": manifest["totals"]["clips_failed"],
                    "iterations_completed": manifest["totals"]["iterations_completed"],
                    "in_flight": in_flight_count,
                    "clips_per_hour": manifest["clips_per_hour"],
                    "per_prompt": {
                        row["label"]: row["clips_ok"] for row in manifest["prompts"]
                    },
                },
            )

    def _run_clip(
        iteration: int,
        spec: dict[str, Any],
        seed: int,
        clip_index: int,
    ) -> dict[str, Any]:
        basename = clip_basename(slug, spec, iteration, seed)
        row: dict[str, Any] = {
            "clip_index": clip_index,
            "iteration": iteration,
            "prompt_index": spec["index"],
            "prompt_label": spec["label"],
            "seed": seed,
            "basename": basename,
            "recorded_at": _now_iso(),
        }
        ref_name = per_prompt_refs.get(spec["index"], default_ref)
        comfy_url: str | None = None
        token: str | None = None
        if gate is not None:
            token = gate.acquire(estimate_job_gb(profile, candidate_id))
        try:
            workflow = load_workflow_path(workflow_path)
            if conditioning == "i2v_ref" and ref_name:
                workflow = _inject_reference_images(workflow, ref_name)
            comfy_url = resolve_comfy_url(profile, candidate_id, strategy="least_busy")
            with url_lock(comfy_url):
                result = comfy_client.generate_for_candidate_with_workflow(
                    candidate_id,
                    workflow,
                    spec["text"],
                    seed=seed,
                    host_profile=profile,
                    tier=tier_label,
                    prompt_set_id=BURST_PROMPT_SET_ID,
                    prompt_id=spec["id"],
                    comparison_job_id=job_id,
                    output_basename=basename,
                    comfy_url=comfy_url,
                    emit_extra={
                        "burst_run_id": slug,
                        "prompt_index": spec["index"],
                        "iteration": iteration,
                        "reference_image": ref_name,
                    },
                )
        except (
            FileNotFoundError,
            TimeoutError,
            httpx.HTTPError,
            json.JSONDecodeError,
            RuntimeError,
            OSError,
            ValueError,
        ) as exc:
            if comfy_url:
                abort_comfy_url_assignment(comfy_url)
            detail = str(exc)
            if isinstance(exc, httpx.HTTPStatusError):
                detail = (
                    f"ComfyUI rejected the prompt (HTTP {exc.response.status_code}): "
                    f"{exc.response.text[:2000]}"
                )
            row.update({"ok": False, "error": detail, "comfyui_url": comfy_url})
            return row
        finally:
            if gate is not None and token is not None:
                gate.release(token)

        rel_out = result.get("output_path")
        resolved = resolve_comfy_output_path(str(rel_out) if rel_out else None)
        comfy_status = result.get("comfy_status")
        ok = comfy_status != "error" and bool(rel_out)
        row.update(
            {
                "ok": ok,
                "output_path": str(resolved) if resolved else None,
                "output_path_comfy": rel_out,
                "on_disk": resolved is not None,
                "wall_seconds": result.get("wall_seconds"),
                "comfyui_url": result.get("comfyui_url") or comfy_url,
                "comfy_prompt_id": result.get("prompt_id"),
                "comfy_status": comfy_status,
                "comfy_error": result.get("comfy_error"),
                "generation_event_id": result.get("event_id"),
            }
        )
        if not ok and not row.get("comfy_error"):
            row["error"] = "ComfyUI finished without reporting a video output"
        return row

    def _record(row: dict[str, Any], in_flight_count: int) -> None:
        nonlocal consecutive_failures
        spec_index = int(row["prompt_index"])
        prompt_row = manifest["prompts"][spec_index]
        _append_jsonl(
            run_dir / "prompts" / specs[spec_index]["folder"] / "clips.jsonl", row
        )
        totals = manifest["totals"]
        totals["attempted"] += 1
        if row.get("ok"):
            totals["clips_ok"] += 1
            prompt_row["clips_ok"] += 1
            consecutive_failures = 0
        else:
            totals["clips_failed"] += 1
            prompt_row["clips_failed"] += 1
            consecutive_failures += 1
            manifest["last_error"] = row.get("error") or row.get("comfy_error")
        iteration = int(row["iteration"])
        done = completed_per_iteration.get(iteration, 0) + 1
        completed_per_iteration[iteration] = done
        if done >= len(specs):
            totals["iterations_completed"] = max(
                totals["iterations_completed"], iteration
            )
        _flush(in_flight_count)

    def _blocked_reason() -> str | None:
        if stop.is_set():
            return "operator_stop"
        if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
            return "consecutive_failures"
        if max_clips is not None and submitted >= max_clips:
            return "max_clips"
        return None

    _flush(0)
    interrupted = False
    plan_exhausted = False
    tasks = _iteration_tasks(specs)
    pending: dict[Future[dict[str, Any]], int] = {}

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        while True:
            while not plan_exhausted and len(pending) < max(1, workers):
                reason = _blocked_reason()
                if reason is not None:
                    stop_reason = stop_reason or reason
                    plan_exhausted = True
                    break
                iteration, spec = next(tasks)
                if max_iterations is not None and iteration > max_iterations:
                    stop_reason = stop_reason or "max_iterations"
                    plan_exhausted = True
                    break
                seed = base_seed + submitted
                submitted += 1
                manifest["totals"]["iterations_started"] = max(
                    manifest["totals"]["iterations_started"], iteration
                )
                future = pool.submit(_run_clip, iteration, spec, seed, submitted)
                pending[future] = submitted

            if stop.is_set() and stop_mode == "interrupt" and not interrupted:
                interrupted = True
                for url in _pool_urls(profile, candidate_id):
                    comfy_client.post_interrupt(url)

            if not pending:
                break
            done, _ = wait(list(pending), return_when=FIRST_COMPLETED)
            for future in done:
                pending.pop(future, None)
                with state_lock:
                    _record(future.result(), len(pending))

    manifest["status"] = "stopped" if stop_reason == "operator_stop" else "completed"
    manifest["stop_reason"] = stop_reason
    _flush(0)

    totals = manifest["totals"]
    return {
        "run_slug": slug,
        "run_dir": str(run_dir),
        "manifest_path": str(manifest_file),
        "profile": profile,
        "candidate_id": candidate_id,
        "workflow": workflow_rel,
        "reference_image_staged": default_ref,
        "reference_loaders": reference_loaders,
        "conditioning": conditioning,
        "reference_ignored": reference_ignored,
        "prompt_count": len(specs),
        "status": manifest["status"],
        "stop_reason": stop_reason,
        "elapsed_s": manifest["elapsed_s"],
        "clips_per_hour": manifest["clips_per_hour"],
        "totals": dict(totals),
        "prompts": [dict(row) for row in manifest["prompts"]],
        "clip_output_root": manifest["clip_output_root"],
    }


def load_burst_manifest(run_slug: str) -> dict[str, Any]:
    validate_run_slug(run_slug)
    path = bursts_root() / run_slug / "manifest.json"
    if not path.is_file():
        raise FileNotFoundError(f"Unknown burst run: {run_slug}")
    return json.loads(path.read_text(encoding="utf-8"))


def list_burst_runs() -> list[dict[str, Any]]:
    root = bursts_root()
    if not root.is_dir():
        return []
    runs: list[dict[str, Any]] = []
    for child in sorted(root.iterdir()):
        manifest_file = child / "manifest.json"
        if not child.is_dir() or not manifest_file.is_file():
            continue
        try:
            data = json.loads(manifest_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        totals = data.get("totals") or {}
        runs.append(
            {
                "run_slug": data.get("run_slug") or child.name,
                "display_name": data.get("display_name"),
                "status": data.get("status"),
                "stop_reason": data.get("stop_reason"),
                "candidate_id": data.get("candidate_id"),
                "profile": data.get("profile"),
                "prompt_count": len(data.get("prompts") or []),
                "clips_ok": totals.get("clips_ok", 0),
                "clips_failed": totals.get("clips_failed", 0),
                "clips_per_hour": data.get("clips_per_hour"),
                "updated_at": data.get("updated_at"),
                "job_id": data.get("job_id"),
            }
        )
    runs.sort(key=lambda row: str(row.get("updated_at") or ""), reverse=True)
    return runs


def burst_run_detail(run_slug: str, *, recent_clips: int = 12) -> dict[str, Any]:
    """Manifest plus the newest clip rows, for the live progress table."""
    manifest = load_burst_manifest(run_slug)
    run_dir = bursts_root() / run_slug
    recent: list[dict[str, Any]] = []
    for prompt_row in manifest.get("prompts") or []:
        clips_file = run_dir / "prompts" / str(prompt_row.get("folder")) / "clips.jsonl"
        if not clips_file.is_file():
            continue
        lines = clips_file.read_text(encoding="utf-8").splitlines()
        for line in lines[-recent_clips:]:
            try:
                recent.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    recent.sort(key=lambda row: str(row.get("recorded_at") or ""), reverse=True)
    return {"manifest": manifest, "recent_clips": recent[:recent_clips]}
