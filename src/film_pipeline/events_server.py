from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, Field

from film_pipeline.events_db import connect, init_db, insert_event, list_events, summary
from film_pipeline.settings import get_settings, repo_root

app = FastAPI(title="Film Stack Events API", version="0.1.0")

_conn: Any = None


def get_conn():
    global _conn
    if _conn is None:
        settings = get_settings()
        db_path = repo_root() / settings.events_db_path
        _conn = connect(db_path)
        init_db(_conn)
    return _conn


def verify_api_key(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> None:
    settings = get_settings()
    if not x_api_key or x_api_key != settings.events_api_key:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


class EventIn(BaseModel):
    event_id: str
    event_type: str
    client_timestamp: Optional[str] = None
    host_profile: Optional[str] = None
    hostname: Optional[str] = None
    tier: Optional[str] = None
    model: Optional[str] = None
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    gpu_seconds: Optional[float] = None
    vram_peak_mb: Optional[float] = None
    wall_seconds: Optional[float] = None
    outcome: Optional[str] = None
    extra: dict[str, Any] = Field(default_factory=dict)

    def to_payload(self) -> dict[str, Any]:
        data = self.model_dump(exclude={"extra"})
        data.update(self.extra)
        return data


@app.on_event("startup")
def startup() -> None:
    get_conn()


@app.get("/v1/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/events", status_code=201)
def post_event(body: EventIn, response: Response, _: None = Depends(verify_api_key)) -> dict[str, Any]:
    conn = get_conn()
    payload = body.to_payload()
    payload["event_id"] = body.event_id
    inserted = insert_event(conn, body.event_id, payload)
    if inserted:
        return {"status": "inserted", "event_id": body.event_id}
    response.status_code = 200
    return {"status": "duplicate", "event_id": body.event_id}


@app.get("/v1/events")
def get_events(limit: int = 50, offset: int = 0, _: None = Depends(verify_api_key)) -> dict[str, Any]:
    conn = get_conn()
    return {"events": list_events(conn, limit=limit, offset=offset)}


@app.get("/v1/summary")
def get_summary(_: None = Depends(verify_api_key)) -> dict[str, Any]:
    conn = get_conn()
    return summary(conn)


def reset_conn_for_tests(db_path: Path) -> None:
    global _conn
    if _conn is not None:
        _conn.close()
    _conn = connect(db_path)
    init_db(_conn)
