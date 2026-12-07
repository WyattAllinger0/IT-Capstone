from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import httpx
from datetime import datetime, timezone

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from film_pipeline import comfy_client, comparison, jobs, ollama_client, prompting, reporting
from film_pipeline.agent import FilmController, OllamaUnavailableError
from film_pipeline.comparison import ComfyUnavailableError, comparison_execution_meta
from film_pipeline.ledger import emit, emit_human_effort
from film_pipeline.profiles import (
    burst_defaults_for_profile,
    candidates_for_profile,
    load_profiles,
    tiers_for_profile,
)
from film_pipeline import burst_run, segment_run
from film_pipeline.burst_run import BurstRunError, burst_conditioning_mode
from film_pipeline.segment_manifest import (
    SegmentResumeError,
    list_segment_projects,
    load_manifest,
    manifest_segment_summary,
)
from film_pipeline.video_merge import MergePathError, merge_clips
from film_pipeline.segment_manifest import projects_root
from film_pipeline import chain_scoring
from film_pipeline.prompting import variant_ids
from film_pipeline.settings import get_settings

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Film Workbench", version="0.1.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

_film = FilmController()


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


def _validate_prompting_variant(variant: str | None) -> None:
    if not variant:
        return
    allowed = variant_ids()
    if allowed and variant not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown prompting_variant {variant!r}; expected one of: {sorted(allowed)}",
        )


@app.get("/api/prompting-variants")
def api_prompting_variants() -> dict[str, Any]:
    cfg = prompting.load_prompting_variants()
    return {
        "default_variant": cfg.get("default_variant"),
        "variants": [
            {"id": v.get("id"), "label": v.get("label"), "description": v.get("description")}
            for v in cfg.get("variants") or []
            if v.get("id")
        ],
    }


@app.get("/api/profiles")
def api_profiles() -> dict[str, Any]:
    profiles = load_profiles()
    return {
        "profiles": [
            {
                "id": p.id,
                "label": p.label,
                "default_tier": p.default_tier,
                "notes": p.notes,
            }
            for p in profiles.values()
        ],
        "default_profile": get_settings().film_stack_profile,
    }


@app.get("/api/models")
def api_models(profile: str) -> dict[str, Any]:
    tiers = tiers_for_profile(profile)
    candidates = candidates_for_profile(profile)
    return {
        "profile": profile,
        "tiers": [
            {
                "id": t.id,
                "label": t.label,
                "wan_version": t.wan_version,
                "vram_hint_gb": t.vram_hint_gb,
                "workflow": t.workflow,
            }
            for t in tiers
        ],
        "candidates": [
            {
                "id": c.id,
                "label": c.label,
                "vram_hint_gb": c.vram_hint_gb,
                "workflow": c.workflow,
                "license": c.license,
            }
            for c in candidates
        ],
    }


@app.get("/api/comparison/prompt-sets")
def api_comparison_prompt_sets() -> dict[str, Any]:
    return {
        "default_set_id": comparison.load_comparison_config()["default_set_id"],
        "sets": comparison.list_prompt_sets(),
    }


@app.get("/api/comparison/results")
def api_comparison_results() -> dict[str, Any]:
    try:
        events = _fetch_events()
        return {"rows": comparison.comparison_result_rows(events)}
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Events store unreachable: {exc}") from exc


@app.get("/api/comparison/export.csv")
def api_comparison_export_csv() -> PlainTextResponse:
    try:
        events = _fetch_events()
        body = comparison.comparison_export_csv(events)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Events store unreachable: {exc}") from exc
    return PlainTextResponse(
        body,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="phase1-comparison.csv"'},
    )


class ComparisonRunRequest(BaseModel):
    profile: str
    candidate_ids: list[str] = Field(min_length=1)
    prompt_set_id: Optional[str] = None
    prompting_variant: Optional[str] = None
    async_job: bool = False


class ComparisonQueueRunRequest(BaseModel):
    profile: str
    candidate_ids: list[str] = Field(min_length=1)
    prompts: list[str] = Field(min_length=1)
    iterations: int = Field(default=1, ge=1, le=32)
    base_seed: int = Field(default=101)
    prompting_variant: Optional[str] = None
    async_job: bool = True


class SegmentRunRequest(BaseModel):
    profile: str
    candidate_id: str
    base_prompt: str = Field(min_length=1)
    execution_mode: str = Field(default="concurrent")
    segment_duration_s: float = Field(default=4.0, gt=0)
    target_duration_s: float = Field(default=60.0, gt=0)
    segment_prompts: Optional[list[str]] = None
    project_id: Optional[str] = None
    seed: Optional[int] = 101
    stitch: bool = True
    async_job: bool = True
    start_segment_index: int = Field(default=0, ge=0)
    end_segment_index: Optional[int] = Field(default=None, ge=0)
    preserve_after_end: bool = True
    display_name: Optional[str] = None


class BurstRunRequest(BaseModel):
    profile: str
    candidate_id: Optional[str] = None
    prompts: list[str] = Field(min_length=1)
    reference_image: Optional[str] = None
    per_prompt_reference_images: Optional[dict[int, str]] = None
    base_seed: int = Field(default=101)
    max_iterations: Optional[int] = Field(default=None, ge=1)
    max_clips: Optional[int] = Field(default=None, ge=1)
    run_slug: Optional[str] = None
    display_name: Optional[str] = None
    stop_mode: Optional[str] = None


class FilmMergeRequest(BaseModel):
    clips: list[str] = Field(min_length=2, max_length=64)
    output_name: Optional[str] = None


class ChainRubricSegmentScore(BaseModel):
    index: int = Field(ge=0)
    scores: dict[str, float]
    notes: Optional[str] = None


class ChainRubricBatchRequest(BaseModel):
    project_id: str = Field(min_length=1)
    reviewer_name: str = Field(min_length=1)
    segments: list[ChainRubricSegmentScore] = Field(min_length=1)


class ChainRubricImportBody(BaseModel):
    csv_text: str = Field(min_length=1)
    project_id: Optional[str] = None


@app.get("/api/comparison/execution")
def api_comparison_execution(profile: str) -> dict[str, Any]:
    return {"profile": profile, "execution": comparison_execution_meta(profile)}


@app.get("/api/comfy/pool-health")
def api_comfy_pool_health(profile: str) -> dict[str, Any]:
    return {
        "profile": profile,
        "instances": segment_run.comfy_pool_health(profile),
        "execution": comparison_execution_meta(profile),
    }


@app.post("/api/film/segment-run")
def api_film_segment_run(body: SegmentRunRequest) -> dict[str, Any]:
    import math

    seg_count = max(1, int(math.ceil(body.target_duration_s / body.segment_duration_s)))
    end_idx = body.end_segment_index if body.end_segment_index is not None else seg_count - 1
    if body.execution_mode not in ("chain", "concurrent"):
        raise HTTPException(status_code=400, detail="execution_mode must be chain or concurrent")
    if body.execution_mode != "chain" and (
        body.start_segment_index > 0 or end_idx < seg_count - 1
    ):
        raise HTTPException(
            status_code=400,
            detail="selective segment resume requires execution_mode chain",
        )

    job_id = jobs.create_job(
        kind="segment_run",
        meta={
            "profile": body.profile,
            "candidate_id": body.candidate_id,
            "execution_mode": body.execution_mode,
        },
    )

    def _execute() -> dict[str, Any]:
        return segment_run.run_segment_batch(
            profile=body.profile,
            candidate_id=body.candidate_id,
            execution_mode=body.execution_mode,  # type: ignore[arg-type]
            base_prompt=body.base_prompt,
            segment_duration_s=body.segment_duration_s,
            target_duration_s=body.target_duration_s,
            segment_prompts=body.segment_prompts,
            project_id=body.project_id,
            comparison_job_id=job_id,
            seed=body.seed,
            stitch=body.stitch,
            start_segment_index=body.start_segment_index,
            end_segment_index=body.end_segment_index,
            preserve_after_end=body.preserve_after_end,
            display_name=body.display_name,
        )

    try:
        if body.async_job:
            jobs.run_in_background(job_id, _execute)
            return {"job_id": job_id, "status": "running"}
        summary = _execute()
        jobs.update_job(job_id, status="completed", result=summary)
        return {"job_id": job_id, "status": "completed", "summary": summary}
    except ComfyUnavailableError as exc:
        jobs.update_job(job_id, status="failed", error=str(exc))
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except (ValueError, SegmentResumeError) as exc:
        jobs.update_job(job_id, status="failed", error=str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        jobs.update_job(job_id, status="failed", error=str(exc))
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/film/segment-projects")
def api_film_segment_projects_list() -> dict[str, Any]:
    return {"projects": list_segment_projects()}


@app.get("/api/film/segment-projects/{project_id}")
def api_film_segment_project_get(project_id: str) -> dict[str, Any]:
    try:
        manifest = load_manifest(project_id)
    except SegmentResumeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "manifest": manifest,
        "summary": manifest_segment_summary(manifest),
    }


REFERENCE_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def _multipart_available() -> bool:
    for module in ("python_multipart", "multipart"):
        try:
            __import__(module)
            return True
        except ImportError:
            continue
    return False


def _store_reference_image(filename: str | None, payload: bytes) -> dict[str, Any]:
    name = Path(filename or "reference.png").name
    if Path(name).suffix.lower() not in REFERENCE_IMAGE_SUFFIXES:
        raise HTTPException(
            status_code=400,
            detail=f"Reference image must be one of: {sorted(REFERENCE_IMAGE_SUFFIXES)}",
        )
    dest_dir = projects_root().parent / "film-refs"
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = dest_dir / f"{stamp}_{name}"
    dest.write_bytes(payload)
    return {"path": str(dest), "filename": dest.name}


# Upload is convenience only: a burst run also accepts a path typed by the operator,
# so the app still boots where python-multipart is not installed yet.
if _multipart_available():

    @app.post("/api/film/reference-images")
    async def api_film_reference_image_upload(
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        """Store a reference still on the Workbench host so a burst run can point at it."""
        return _store_reference_image(file.filename, await file.read())

else:

    @app.post("/api/film/reference-images")
    def api_film_reference_image_upload_unavailable() -> dict[str, Any]:
        raise HTTPException(
            status_code=503,
            detail=(
                "Reference image upload needs python-multipart: "
                "pip install -r requirements.txt (or pass reference_image as a path)"
            ),
        )


@app.get("/api/film/burst-defaults")
def api_film_burst_defaults(profile: str) -> dict[str, Any]:
    defaults = burst_defaults_for_profile(profile)
    candidate_id = defaults.get("candidate_id")
    conditioning = burst_conditioning_mode(candidate_id) if candidate_id else "t2v"
    return {
        "profile": profile,
        "candidate_id": candidate_id,
        "stop_mode": defaults.get("stop_mode") or "drain",
        "conditioning": conditioning,
        "reference_image_required": conditioning == "i2v_ref",
    }


@app.post("/api/film/burst-run")
def api_film_burst_run(body: BurstRunRequest) -> dict[str, Any]:
    defaults = burst_defaults_for_profile(body.profile)
    candidate_id = body.candidate_id or defaults.get("candidate_id")
    if not candidate_id:
        raise HTTPException(
            status_code=400,
            detail=(
                f"No candidate_id given and profile {body.profile!r} has no "
                "burst_defaults.candidate_id"
            ),
        )
    stop_mode = body.stop_mode or defaults.get("stop_mode") or "drain"
    if stop_mode not in ("drain", "interrupt"):
        raise HTTPException(status_code=400, detail="stop_mode must be drain or interrupt")

    # Validate before the job starts so bad input is a 400, not a failed job.
    try:
        burst_run.build_prompt_specs(body.prompts)
        burst_run.validate_candidate(body.profile, candidate_id)
        run_slug = body.run_slug or burst_run.default_run_slug(body.display_name)
        burst_run.validate_run_slug(run_slug)
    except BurstRunError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    job_id = jobs.create_job(
        kind="burst_run",
        meta={
            "profile": body.profile,
            "candidate_id": candidate_id,
            "prompt_count": len(body.prompts),
            "stop_mode": stop_mode,
            "run_slug": run_slug,
        },
    )
    stop_event = jobs.cancel_event(job_id)

    def _execute() -> dict[str, Any]:
        return burst_run.run_burst_loop(
            profile=body.profile,
            candidate_id=candidate_id,
            prompt_texts=body.prompts,
            reference_image=body.reference_image,
            per_prompt_reference_images=body.per_prompt_reference_images,
            base_seed=body.base_seed,
            max_iterations=body.max_iterations,
            max_clips=body.max_clips,
            run_slug=run_slug,
            display_name=body.display_name,
            job_id=job_id,
            stop_event=stop_event,
            stop_mode=stop_mode,  # type: ignore[arg-type]
        )

    jobs.run_in_background(job_id, _execute)
    return {
        "job_id": job_id,
        "status": "running",
        "candidate_id": candidate_id,
        "stop_mode": stop_mode,
        "run_slug": run_slug,
    }


@app.get("/api/film/burst-runs")
def api_film_burst_runs_list() -> dict[str, Any]:
    return {"runs": burst_run.list_burst_runs()}


@app.get("/api/film/burst-runs/{run_slug}")
def api_film_burst_run_get(run_slug: str, recent_clips: int = 12) -> dict[str, Any]:
    try:
        return burst_run.burst_run_detail(run_slug, recent_clips=max(1, recent_clips))
    except BurstRunError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/film/merge")
def api_film_merge(body: FilmMergeRequest) -> dict[str, Any]:
    from film_pipeline.frames import ffmpeg_available

    if not ffmpeg_available():
        raise HTTPException(status_code=503, detail="ffmpeg is not available on PATH")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    name = (body.output_name or f"merged_{stamp}.mp4").strip()
    if not name.endswith(".mp4"):
        name += ".mp4"
    if "/" in name or "\\" in name or name.startswith("."):
        raise HTTPException(status_code=400, detail="invalid output_name")
    out_dir = projects_root() / "merges"
    out_path = out_dir / name
    try:
        return merge_clips(body.clips, out_path)
    except MergePathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (ValueError, RuntimeError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/film/chain-results/{project_id}")
def api_film_chain_results(
    project_id: str,
    reviewer_name: Optional[str] = None,
) -> dict[str, Any]:
    try:
        return chain_scoring.build_chain_results(project_id, reviewer_name=reviewer_name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/film/chain-results/{project_id}/rubric-template.csv")
def api_film_chain_rubric_template(project_id: str) -> PlainTextResponse:
    try:
        body = chain_scoring.export_chain_rubric_wide_csv(
            project_id, include_scores=False
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return PlainTextResponse(
        body,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="chain-{project_id}-template.csv"'
        },
    )


@app.get("/api/film/chain-results/{project_id}/rubric-export.csv")
def api_film_chain_rubric_export(
    project_id: str,
    reviewer_name: str = Query(..., min_length=1),
) -> PlainTextResponse:
    try:
        body = chain_scoring.export_chain_rubric_wide_csv(
            project_id, reviewer_name=reviewer_name, include_scores=True
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return PlainTextResponse(
        body,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="chain-{project_id}-scores.csv"'
        },
    )


@app.post("/api/film/chain-results/rubric-batch")
def api_film_chain_rubric_batch(body: ChainRubricBatchRequest) -> dict[str, Any]:
    rubric = reporting.load_rubric_config()
    allowed = {d["id"] for d in rubric.get("dimensions", []) if d.get("id")}
    if not allowed:
        raise HTTPException(status_code=500, detail="Rubric config has no dimensions")
    try:
        manifest = load_manifest(body.project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    reviewer = body.reviewer_name.strip()
    saved_segments = 0

    def _generation_event_id(index: int) -> str:
        for s in manifest.get("segments") or []:
            if isinstance(s, dict) and int(s.get("index", -1)) == index:
                return str(s.get("generation_event_id") or "")
        return ""

    settings = get_settings()
    for seg in body.segments:
        missing = sorted(allowed - set(seg.scores.keys()))
        extra = sorted(set(seg.scores.keys()) - allowed)
        if missing:
            raise HTTPException(
                status_code=400,
                detail=f"segment {seg.index}: missing dimensions {missing}",
            )
        if extra:
            raise HTTPException(
                status_code=400,
                detail=f"segment {seg.index}: unknown dimensions {extra}",
            )
        notes = (seg.notes or "").strip()
        gen_id = _generation_event_id(seg.index)
        for dim in allowed:
            score = float(seg.scores[dim])
            if score < 1 or score > 5:
                raise HTTPException(
                    status_code=400,
                    detail=f"segment {seg.index}: score for {dim!r} must be 1–5",
                )
            csv_row = chain_scoring.rubric_row_dict(
                project_id=body.project_id,
                index=seg.index,
                dimension=dim,
                score=score,
                reviewer_name=reviewer,
                host_profile=settings.film_stack_profile,
                notes=notes,
                generation_event_id=gen_id,
            )
            reporting.upsert_rubric_row(csv_row)
            _save_rubric_row(
                scene_id=csv_row["scene_id"],
                dimension=dim,
                score=score,
                reviewer_name=reviewer,
                iteration=1,
                condition=chain_scoring.CHAIN_CONDITION,
                comparison_event_id=csv_row["comparison_event_id"],
                notes=notes,
                upsert=True,
            )
        saved_segments += 1
    return {"ok": True, "saved_segments": saved_segments}


@app.post("/api/film/chain-results/rubric-import")
def api_film_chain_rubric_import(body: ChainRubricImportBody) -> dict[str, Any]:
    try:
        stats = chain_scoring.import_chain_rubric_csv(
            body.csv_text, project_id=body.project_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, **stats}


@app.post("/api/comparison/run")
def api_comparison_run(body: ComparisonRunRequest) -> dict[str, Any]:
    _validate_prompting_variant(body.prompting_variant)
    job_id = jobs.create_job(
        kind="comparison",
        meta={
            "profile": body.profile,
            "candidate_ids": body.candidate_ids,
            "prompt_set_id": body.prompt_set_id,
        },
    )

    def _execute() -> dict[str, Any]:
        return comparison.run_comparison_batch(
            profile=body.profile,
            candidate_ids=body.candidate_ids,
            prompt_set_id=body.prompt_set_id,
            comparison_job_id=job_id,
            prompting_variant=body.prompting_variant,
        )

    try:
        if body.async_job:
            jobs.run_in_background(job_id, _execute)
            return {"job_id": job_id, "status": "running"}
        summary = _execute()
        jobs.update_job(job_id, status="completed", result=summary)
        return {"job_id": job_id, "status": "completed", "summary": summary}
    except ComfyUnavailableError as exc:
        jobs.update_job(job_id, status="failed", error=str(exc))
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        jobs.update_job(job_id, status="failed", error=str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        jobs.update_job(job_id, status="failed", error=str(exc))
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/comparison/queue-run")
def api_comparison_queue_run(body: ComparisonQueueRunRequest) -> dict[str, Any]:
    _validate_prompting_variant(body.prompting_variant)
    job_id = jobs.create_job(
        kind="comparison_queue",
        meta={
            "profile": body.profile,
            "candidate_ids": body.candidate_ids,
            "prompt_count": len(body.prompts),
            "iterations": body.iterations,
        },
    )

    def _execute() -> dict[str, Any]:
        return comparison.run_custom_queue_batch(
            profile=body.profile,
            candidate_ids=body.candidate_ids,
            prompt_texts=body.prompts,
            iterations=body.iterations,
            base_seed=body.base_seed,
            comparison_job_id=job_id,
            prompting_variant=body.prompting_variant,
        )

    try:
        if body.async_job:
            jobs.run_in_background(job_id, _execute)
            return {"job_id": job_id, "status": "running"}
        summary = _execute()
        jobs.update_job(job_id, status="completed", result=summary)
        return {"job_id": job_id, "status": "completed", "summary": summary}
    except ComfyUnavailableError as exc:
        jobs.update_job(job_id, status="failed", error=str(exc))
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        jobs.update_job(job_id, status="failed", error=str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        jobs.update_job(job_id, status="failed", error=str(exc))
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/jobs/{job_id}")
def api_job_status(job_id: str) -> dict[str, Any]:
    job = jobs.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Unknown job: {job_id}")
    return job


@app.post("/api/jobs/{job_id}/stop")
def api_job_stop(job_id: str) -> dict[str, Any]:
    job = jobs.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Unknown job: {job_id}")
    requested = jobs.request_cancel(job_id)
    return {
        "job_id": job_id,
        "stop_requested": requested,
        "status": (jobs.get_job(job_id) or {}).get("status"),
    }


def _film_http_errors(exc: Exception) -> HTTPException:
    if isinstance(exc, OllamaUnavailableError):
        return HTTPException(status_code=502, detail=str(exc))
    if isinstance(exc, ComfyUnavailableError):
        return HTTPException(status_code=502, detail=str(exc))
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, TimeoutError):
        return HTTPException(status_code=504, detail=str(exc))
    if isinstance(exc, httpx.HTTPError):
        return HTTPException(status_code=502, detail=f"Upstream error: {exc}")
    return HTTPException(status_code=500, detail=str(exc))


class FilmProjectCreate(BaseModel):
    title: str = Field(min_length=1)
    concept: str = Field(min_length=1)
    profile: str
    tier: str
    condition: Optional[str] = None
    prompting_variant: Optional[str] = None


class FilmStoryBibleUpdate(BaseModel):
    logline: Optional[str] = None
    tone: Optional[str] = None
    visual_style: Optional[str] = None
    characters: Optional[list[dict[str, Any]]] = None
    constraints: Optional[list[str]] = None


class FilmSceneDecision(BaseModel):
    decision: str = Field(min_length=1)


class FilmAsyncBody(BaseModel):
    async_job: bool = False


@app.get("/api/film/projects")
def api_film_projects_list() -> dict[str, Any]:
    return {"projects": _film.list_projects()}


@app.post("/api/film/projects")
def api_film_projects_create(body: FilmProjectCreate) -> dict[str, Any]:
    allowed = {t.id for t in tiers_for_profile(body.profile)}
    if body.tier not in allowed:
        raise HTTPException(status_code=400, detail=f"Tier {body.tier} not allowed for profile {body.profile}")
    try:
        _validate_prompting_variant(body.prompting_variant)
        project = _film.create_project(
            title=body.title,
            concept=body.concept,
            profile=body.profile,
            tier=body.tier,
            condition=body.condition or "agentic",
            prompting_variant=body.prompting_variant,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"project": project.model_dump()}


@app.get("/api/film/projects/{project_id}")
def api_film_project_get(project_id: str) -> dict[str, Any]:
    try:
        project = _film.get_project(project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"project": project.model_dump()}


@app.post("/api/film/projects/{project_id}/plan")
def api_film_project_plan(project_id: str, body: FilmAsyncBody = FilmAsyncBody()) -> dict[str, Any]:
    return _film_run_job(project_id, "plan", body.async_job, lambda: _film.plan(project_id).model_dump())


@app.post("/api/film/projects/{project_id}/approve-plan")
def api_film_project_approve_plan(project_id: str) -> dict[str, Any]:
    try:
        project = _film.approve_plan(project_id)
    except (FileNotFoundError, ValueError) as exc:
        raise _film_http_errors(exc) from exc
    return {"project": project.model_dump()}


@app.get("/api/film/projects/{project_id}/story-bible")
def api_film_story_bible_get(project_id: str) -> dict[str, Any]:
    try:
        project = _film.get_project(project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"story_bible": project.story_bible.model_dump()}


@app.put("/api/film/projects/{project_id}/story-bible")
def api_film_story_bible_put(project_id: str, body: FilmStoryBibleUpdate) -> dict[str, Any]:
    patch = body.model_dump(exclude_none=True)
    try:
        project = _film.update_story_bible(project_id, patch)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"story_bible": project.story_bible.model_dump()}


def _film_run_job(
    project_id: str,
    step: str,
    async_job: bool,
    fn: Any,
) -> dict[str, Any]:
    job_id = jobs.create_job(kind="film", meta={"project_id": project_id, "step": step})

    def _execute() -> dict[str, Any]:
        try:
            return fn()
        except Exception as exc:
            raise exc

    if async_job:
        jobs.run_in_background(job_id, fn)
        return {"job_id": job_id, "status": "running", "step": step}

    try:
        result = fn()
        jobs.update_job(job_id, status="completed", result=result)
        return {"job_id": job_id, "status": "completed", "step": step, "result": result}
    except Exception as exc:
        jobs.update_job(job_id, status="failed", error=str(exc))
        raise _film_http_errors(exc) from exc


@app.post("/api/film/projects/{project_id}/scenes/{scene_id}/generate")
def api_film_scene_generate(
    project_id: str,
    scene_id: str,
    body: FilmAsyncBody = FilmAsyncBody(),
) -> dict[str, Any]:
    return _film_run_job(
        project_id,
        "generate",
        body.async_job,
        lambda: _film.generate_scene(project_id, scene_id).model_dump(),
    )


@app.post("/api/film/projects/{project_id}/scenes/{scene_id}/evaluate")
def api_film_scene_evaluate(
    project_id: str,
    scene_id: str,
    body: FilmAsyncBody = FilmAsyncBody(),
) -> dict[str, Any]:
    return _film_run_job(
        project_id,
        "evaluate",
        body.async_job,
        lambda: _film.evaluate_scene(project_id, scene_id).model_dump(),
    )


@app.post("/api/film/projects/{project_id}/scenes/{scene_id}/decision")
def api_film_scene_decision(project_id: str, scene_id: str, body: FilmSceneDecision) -> dict[str, Any]:
    decision = body.decision.strip().lower()
    if decision not in ("accept", "retry", "flag"):
        raise HTTPException(status_code=400, detail="decision must be accept, retry, or flag")
    try:
        project = _film.apply_decision(project_id, scene_id, decision)  # type: ignore[arg-type]
    except (FileNotFoundError, ValueError) as exc:
        raise _film_http_errors(exc) from exc
    return {"project": project.model_dump()}


@app.get("/api/candidates")
def api_candidates(profile: str) -> dict[str, Any]:
    candidates = candidates_for_profile(profile)
    return {
        "profile": profile,
        "candidates": [
            {
                "id": c.id,
                "label": c.label,
                "vram_hint_gb": c.vram_hint_gb,
                "workflow": c.workflow,
                "license": c.license,
            }
            for c in candidates
        ],
    }


def _fetch_events(limit: int = 500) -> list[dict[str, Any]]:
    settings = get_settings()
    url = settings.events_store_url.rstrip("/") + f"/v1/events?limit={limit}"
    headers = {"X-API-Key": settings.events_api_key}
    with httpx.Client(timeout=15.0) as client:
        resp = client.get(url, headers=headers)
        resp.raise_for_status()
        data = resp.json()
    return list(data.get("events") or [])


@app.get("/api/proposal/tables")
def api_proposal_tables() -> dict[str, Any]:
    return {"tables": reporting.load_proposal_tables()}


@app.get("/api/rubric/config")
def api_rubric_config() -> dict[str, Any]:
    return reporting.load_rubric_config()


@app.get("/api/reports/series")
def api_reports_series(chart: str = Query(..., min_length=1)) -> dict[str, Any]:
    try:
        events = _fetch_events()
        return reporting.build_series(chart, events)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Events store unreachable: {exc}") from exc


@app.get("/api/reports/export.csv")
def api_reports_export_csv() -> PlainTextResponse:
    try:
        events = _fetch_events()
        body = reporting.export_report_csv(events)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Events store unreachable: {exc}") from exc
    return PlainTextResponse(
        body,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="workbench-report.csv"'},
    )


class RubricRequest(BaseModel):
    scene_id: str = Field(min_length=1)
    dimension: str = Field(min_length=1)
    score: float = Field(ge=1, le=5)
    reviewer_name: Optional[str] = None
    iteration: int = Field(default=1, ge=1)
    condition: Optional[str] = None
    comparison_event_id: Optional[str] = None
    notes: Optional[str] = None
    upsert: bool = True


class RubricBatchRequest(BaseModel):
    scene_id: str = Field(min_length=1)
    comparison_event_id: str = Field(min_length=1)
    reviewer_name: str = Field(min_length=1)
    scores: dict[str, float]
    condition: Optional[str] = "comparison"
    notes: Optional[str] = None
    upsert: bool = True


class HumanEffortRequest(BaseModel):
    scene_id: str = Field(min_length=1)
    effort_minutes: float = Field(gt=0)
    task: str = Field(min_length=1)
    condition: Optional[str] = None
    prompting_variant: Optional[str] = None
    notes: Optional[str] = None


@app.post("/api/human-effort")
def api_human_effort(body: HumanEffortRequest) -> dict[str, Any]:
    _validate_prompting_variant(body.prompting_variant)
    settings = get_settings()
    extra: dict[str, Any] = {}
    if body.notes:
        extra["notes"] = body.notes
    emit_result = emit_human_effort(
        host_profile=settings.film_stack_profile,
        effort_minutes=body.effort_minutes,
        task=body.task.strip(),
        outcome="ok",
        condition=body.condition,
        scene_id=body.scene_id,
        prompting_variant=body.prompting_variant,
        extra=extra,
    )
    return {"ok": True, "event": emit_result}


class RubricImportBody(BaseModel):
    csv_text: str = Field(min_length=1)


@app.post("/api/rubric/import")
def api_rubric_import(body: RubricImportBody) -> dict[str, Any]:
    try:
        stats = reporting.import_rubric_csv(body.csv_text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, **stats}


def _save_rubric_row(
    *,
    scene_id: str,
    dimension: str,
    score: float,
    reviewer_name: str | None,
    iteration: int,
    condition: str | None,
    comparison_event_id: str | None,
    notes: str | None,
    upsert: bool,
) -> dict[str, Any]:
    rubric = reporting.load_rubric_config()
    allowed = {d["id"] for d in rubric.get("dimensions", []) if d.get("id")}
    if allowed and dimension not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown dimension {dimension!r}; expected one of: {sorted(allowed)}",
        )
    settings = get_settings()
    recorded_at = datetime.now(timezone.utc).isoformat()
    reviewer = (reviewer_name or "").strip() or None
    extra: dict[str, Any] = {
        "scene_id": scene_id,
        "iteration": iteration,
        "dimension": dimension,
        "score": score,
        "condition": condition,
        "notes": notes,
    }
    if reviewer:
        extra["reviewer_name"] = reviewer
    if comparison_event_id:
        extra["comparison_event_id"] = comparison_event_id
    emit_result = emit(
        reporting.RUBRIC_EVENT,
        host_profile=settings.film_stack_profile,
        outcome="ok",
        extra=extra,
    )
    event_id = emit_result.get("event_id") or ""
    row = {
        "recorded_at": recorded_at,
        "scene_id": scene_id,
        "comparison_event_id": comparison_event_id or "",
        "reviewer_name": reviewer or "",
        "iteration": iteration,
        "dimension": dimension,
        "score": score,
        "condition": condition or "comparison",
        "host_profile": settings.film_stack_profile,
        "notes": notes or "",
        "event_id": event_id,
    }
    if upsert and comparison_event_id and reviewer:
        reporting.upsert_rubric_row(row)
    else:
        reporting.append_rubric_row(row)
    return emit_result


@app.get("/api/rubric/reviewers")
def api_rubric_reviewers(comparison_event_id: str = Query(..., min_length=1)) -> dict[str, Any]:
    try:
        events = _fetch_events()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Events store unreachable: {exc}") from exc
    return {
        "comparison_event_id": comparison_event_id,
        "reviewers": reporting.list_rubric_reviewers(comparison_event_id, events=events),
    }


@app.get("/api/rubric/for-reviewer")
def api_rubric_for_reviewer(
    comparison_event_id: str = Query(..., min_length=1),
    reviewer_name: str = Query(..., min_length=1),
) -> dict[str, Any]:
    try:
        events = _fetch_events()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Events store unreachable: {exc}") from exc
    scores = reporting.rubric_scores_for_reviewer(
        comparison_event_id=comparison_event_id,
        reviewer_name=reviewer_name,
        events=events,
    )
    return {
        "comparison_event_id": comparison_event_id,
        "reviewer_name": reviewer_name.strip(),
        "scores": scores,
        "found": bool(scores),
    }


@app.delete("/api/rubric/for-reviewer")
def api_rubric_delete_reviewer(
    comparison_event_id: str = Query(..., min_length=1),
    reviewer_name: str = Query(..., min_length=1),
) -> dict[str, Any]:
    removed = reporting.delete_rubric_for_reviewer(
        comparison_event_id=comparison_event_id,
        reviewer_name=reviewer_name,
    )
    return {"ok": True, "removed_rows": removed}


@app.post("/api/rubric/batch")
def api_rubric_batch(body: RubricBatchRequest) -> dict[str, Any]:
    rubric = reporting.load_rubric_config()
    allowed = {d["id"] for d in rubric.get("dimensions", []) if d.get("id")}
    if not allowed:
        raise HTTPException(status_code=500, detail="Rubric config has no dimensions")
    missing = sorted(set(allowed) - set(body.scores.keys()))
    extra_dims = sorted(set(body.scores.keys()) - allowed)
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"Missing scores for dimensions: {missing}",
        )
    if extra_dims:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown dimensions in scores: {extra_dims}",
        )
    reviewer = body.reviewer_name.strip()
    events_out: list[dict[str, Any]] = []
    for dim in allowed:
        score = float(body.scores[dim])
        if score < 1 or score > 5:
            raise HTTPException(status_code=400, detail=f"Score for {dim!r} must be between 1 and 5")
        events_out.append(
            _save_rubric_row(
                scene_id=body.scene_id,
                dimension=dim,
                score=score,
                reviewer_name=reviewer,
                iteration=1,
                condition=body.condition,
                comparison_event_id=body.comparison_event_id,
                notes=body.notes,
                upsert=body.upsert,
            )
        )
    return {"ok": True, "saved_dimensions": len(events_out), "events": events_out}


@app.post("/api/rubric")
def api_rubric(body: RubricRequest) -> dict[str, Any]:
    emit_result = _save_rubric_row(
        scene_id=body.scene_id,
        dimension=body.dimension,
        score=body.score,
        reviewer_name=body.reviewer_name,
        iteration=body.iteration,
        condition=body.condition,
        comparison_event_id=body.comparison_event_id,
        notes=body.notes,
        upsert=body.upsert,
    )
    return {"ok": True, "event": emit_result}


@app.get("/api/ledger")
def api_ledger(limit: int = 50) -> dict[str, Any]:
    settings = get_settings()
    url = settings.events_store_url.rstrip("/") + f"/v1/events?limit={limit}"
    headers = {"X-API-Key": settings.events_api_key}
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.get(url, headers=headers)
            resp.raise_for_status()
            return resp.json()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Events store unreachable: {exc}") from exc


@app.get("/api/summary")
def api_summary() -> dict[str, Any]:
    settings = get_settings()
    url = settings.events_store_url.rstrip("/") + "/v1/summary"
    headers = {"X-API-Key": settings.events_api_key}
    with httpx.Client(timeout=15.0) as client:
        resp = client.get(url, headers=headers)
        resp.raise_for_status()
        return resp.json()


class SmokeRequest(BaseModel):
    profile: str
    tier: str
    prompt: str = Field(min_length=1)
    seed: Optional[int] = None
    condition: Optional[str] = None
    scene_id: Optional[str] = None
    attempt: Optional[int] = Field(default=None, ge=1)
    prompting_variant: Optional[str] = None
    model_candidate: Optional[str] = None


class AgentRequest(BaseModel):
    profile: str
    tier: str
    idea: str = Field(min_length=1)
    seed: Optional[int] = None
    condition: Optional[str] = None
    scene_id: Optional[str] = None
    attempt: Optional[int] = Field(default=None, ge=1)
    prompting_variant: Optional[str] = None
    model_candidate: Optional[str] = None


@app.post("/api/generate/smoke")
def api_generate_smoke(body: SmokeRequest) -> dict[str, Any]:
    allowed = {t.id for t in tiers_for_profile(body.profile)}
    if body.tier not in allowed:
        raise HTTPException(status_code=400, detail=f"Tier {body.tier} not allowed for profile {body.profile}")
    _validate_prompting_variant(body.prompting_variant)
    try:
        return comfy_client.generate_smoke(
            body.tier,
            body.prompt,
            seed=body.seed,
            host_profile=body.profile,
            condition=body.condition or "direct",
            scene_id=body.scene_id,
            attempt=body.attempt,
            prompting_variant=body.prompting_variant,
            model_candidate=body.model_candidate,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"ComfyUI error: {exc}") from exc
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc


@app.post("/api/generate/agent")
def api_generate_agent(body: AgentRequest) -> dict[str, Any]:
    """Shortcut: plan + clip. Prefer Film tab project flow for multi-scene work."""
    allowed = {t.id for t in tiers_for_profile(body.profile)}
    if body.tier not in allowed:
        raise HTTPException(status_code=400, detail=f"Tier {body.tier} not allowed for profile {body.profile}")
    _validate_prompting_variant(body.prompting_variant)
    try:
        return _film.run_quick_agent(
            profile=body.profile,
            tier=body.tier,
            idea=body.idea,
            seed=body.seed,
            condition=body.condition or "agentic",
            scene_id=body.scene_id,
            attempt=body.attempt,
            prompting_variant=body.prompting_variant,
            model_candidate=body.model_candidate,
        )
    except OllamaUnavailableError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ComfyUnavailableError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"ComfyUI error: {exc}") from exc
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    settings = get_settings()
    events_ok = False
    summary: dict[str, Any] = {}
    try:
        with httpx.Client(timeout=5.0) as client:
            base = settings.events_store_url.rstrip("/")
            headers = {"X-API-Key": settings.events_api_key}
            r = client.get(base + "/v1/health")
            events_ok = r.status_code == 200
            if events_ok:
                s = client.get(base + "/v1/summary", headers=headers)
                if s.status_code == 200:
                    summary = s.json()
    except httpx.HTTPError:
        events_ok = False
    comfy_ok = comfy_client.ping()
    pool_health: list[dict[str, Any]] = []
    exec_meta: dict[str, Any] | None = None
    profile = settings.film_stack_profile
    try:
        pool_health = segment_run.comfy_pool_health(profile)
        exec_meta = comparison_execution_meta(profile)
        if pool_health:
            comfy_ok = any(row.get("reachable") for row in pool_health)
    except OSError:
        pass
    lm_ok = ollama_client.ping()
    from film_pipeline import frames as frames_mod
    from film_pipeline.kulla_config import framework_installed, load_kulla_yaml

    kulla_cfg = load_kulla_yaml()
    return {
        "workbench": "ok",
        "events_store": events_ok,
        "comfyui": comfy_ok,
        "comfy_pool": pool_health,
        "comparison_execution": exec_meta,
        "lm": lm_ok,
        "ffmpeg": frames_mod.ffmpeg_available(),
        "kulla_enabled": settings.kulla_enabled,
        "kulla_substrate_installed": framework_installed(),
        "kulla_framework_version": kulla_cfg.get("framework_version"),
        "profile": settings.film_stack_profile,
        "summary": summary,
    }
