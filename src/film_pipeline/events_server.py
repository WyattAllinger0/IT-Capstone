from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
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


async def verify_api_key(
    request: Request,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> None:
    settings = get_settings()
    # region agent log
    try:
        import hashlib
        import json
        import time

        expected = settings.events_api_key or ""
        provided = x_api_key or ""
        body_meta: dict[str, Any] = {}
        if request.method == "POST":
            try:
                raw = await request.body()
                parsed = json.loads(raw.decode("utf-8")) if raw else {}
                extra = parsed.get("extra") if isinstance(parsed.get("extra"), dict) else {}
                body_meta = {
                    "event_type": parsed.get("event_type"),
                    "hostname": parsed.get("hostname"),
                    "host_profile": parsed.get("host_profile"),
                    "scene_id": extra.get("scene_id"),
                    "dimension": extra.get("dimension"),
                    "body_bytes": len(raw),
                }
            except Exception as exc:
                body_meta = {"body_parse_error": type(exc).__name__}
        with open(
            "/Users/wallinger/Documents/GitHub/School/IT-Capstone/.cursor/debug-a67d38.log",
            "a",
            encoding="utf-8",
        ) as fh:
            fh.write(
                json.dumps(
                    {
                        "sessionId": "a67d38",
                        "runId": "pre-fix",
                        "hypothesisId": "A-B-C",
                        "location": "events_server.py:verify_api_key",
                        "message": "api key check",
                        "data": {
                            "method": request.method,
                            "path": request.url.path,
                            "query": str(request.url.query),
                            "header_present": bool(provided),
                            "provided_len": len(provided),
                            "expected_len": len(expected),
                            "provided_sha12": hashlib.sha256(provided.encode()).hexdigest()[:12] if provided else "",
                            "expected_sha12": hashlib.sha256(expected.encode()).hexdigest()[:12] if expected else "",
                            "match": bool(provided) and provided == expected,
                            "provided_is_default": provided == "dev-key-change-me",
                            "provided_is_test_key": provided == "test-key",
                            "expected_is_default": expected == "dev-key-change-me",
                            "expected_is_test_key": expected == "test-key",
                            "provided_has_edge_whitespace": provided != provided.strip(),
                            "user_agent": request.headers.get("user-agent", ""),
                            "header_names": sorted(request.headers.keys()),
                            **body_meta,
                        },
                        "timestamp": int(time.time() * 1000),
                    }
                )
                + "\n"
            )
    except Exception:
        pass
    # endregion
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
