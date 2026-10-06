from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import httpx
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from film_pipeline import comfy_client, ollama_client, reporting
from film_pipeline.ledger import emit
from film_pipeline.profiles import candidates_for_profile, load_profiles, tiers_for_profile
from film_pipeline.settings import get_settings

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Film Workbench", version="0.1.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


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
    iteration: int = Field(default=1, ge=1)
    condition: Optional[str] = None
    notes: Optional[str] = None


@app.post("/api/rubric")
def api_rubric(body: RubricRequest) -> dict[str, Any]:
    rubric = reporting.load_rubric_config()
    allowed = {d["id"] for d in rubric.get("dimensions", []) if d.get("id")}
    if allowed and body.dimension not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown dimension {body.dimension!r}; expected one of: {sorted(allowed)}",
        )
    settings = get_settings()
    recorded_at = datetime.now(timezone.utc).isoformat()
    emit_result = emit(
        reporting.RUBRIC_EVENT,
        host_profile=settings.film_stack_profile,
        outcome="ok",
        extra={
            "scene_id": body.scene_id,
            "iteration": body.iteration,
            "dimension": body.dimension,
            "score": body.score,
            "condition": body.condition,
            "notes": body.notes,
        },
    )
    event_id = emit_result.get("event_id") or ""
    reporting.append_rubric_row(
        {
            "recorded_at": recorded_at,
            "scene_id": body.scene_id,
            "iteration": body.iteration,
            "dimension": body.dimension,
            "score": body.score,
            "condition": body.condition or "",
            "host_profile": settings.film_stack_profile,
            "notes": body.notes or "",
            "event_id": event_id,
        }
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
    try:
        return comfy_client.generate_smoke(
            body.tier,
            body.prompt,
            seed=body.seed,
            host_profile=body.profile,
            condition=body.condition,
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
    allowed = {t.id for t in tiers_for_profile(body.profile)}
    if body.tier not in allowed:
        raise HTTPException(status_code=400, detail=f"Tier {body.tier} not allowed for profile {body.profile}")
    plan = ollama_client.plan_scene_prompt(
        body.idea,
        host_profile=body.profile,
        condition=body.condition,
        scene_id=body.scene_id,
        attempt=body.attempt,
        prompting_variant=body.prompting_variant,
        model_candidate=body.model_candidate,
    )
    try:
        video = comfy_client.generate_smoke(
            body.tier,
            plan["scene_prompt"],
            seed=body.seed,
            host_profile=body.profile,
            condition=body.condition,
            scene_id=body.scene_id,
            attempt=body.attempt,
            prompting_variant=body.prompting_variant,
            model_candidate=body.model_candidate,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"ComfyUI error: {exc}") from exc
    return {"plan": plan, "video": video}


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
    lm_ok = ollama_client.ping()
    return {
        "workbench": "ok",
        "events_store": events_ok,
        "comfyui": comfy_ok,
        "lm": lm_ok,
        "kulla_enabled": settings.kulla_enabled,
        "profile": settings.film_stack_profile,
        "summary": summary,
    }
