from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS events (
            event_id TEXT PRIMARY KEY,
            payload TEXT NOT NULL,
            recorded_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    conn.commit()


def insert_event(conn: sqlite3.Connection, event_id: str, payload: dict[str, Any]) -> bool:
    """Returns True if inserted, False if duplicate."""
    try:
        conn.execute(
            "INSERT INTO events (event_id, payload) VALUES (?, ?)",
            (event_id, json.dumps(payload)),
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False


def list_events(conn: sqlite3.Connection, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT event_id, payload, recorded_at FROM events ORDER BY recorded_at DESC LIMIT ? OFFSET ?",
        (limit, offset),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        p = json.loads(row["payload"])
        p.setdefault("event_id", row["event_id"])
        p["recorded_at"] = row["recorded_at"]
        out.append(p)
    return out


def summary(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute("SELECT payload FROM events").fetchall()
    total_events = len(rows)
    llm_tokens = 0
    video_gpu_seconds = 0.0
    by_profile: dict[str, int] = {}
    for row in rows:
        p = json.loads(row["payload"])
        et = p.get("event_type")
        if et == "llm_call":
            llm_tokens += int(p.get("total_tokens") or 0)
        elif et in ("video_gen", "model_comparison"):
            video_gpu_seconds += float(p.get("gpu_seconds") or 0)
        prof = p.get("host_profile") or "unknown"
        by_profile[prof] = by_profile.get(prof, 0) + 1
    return {
        "total_events": total_events,
        "llm_total_tokens": llm_tokens,
        "video_gpu_seconds": video_gpu_seconds,
        "events_by_profile": by_profile,
    }
