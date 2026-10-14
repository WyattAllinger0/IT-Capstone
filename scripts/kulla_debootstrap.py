#!/usr/bin/env python3
"""Debootstrap IT-Capstone to Kulla substrate-only (no project MCP).

Refreshes peripheral substrate and root AGENTS.md, updates harness for
substrate-only Cursor operation, removes `.mcp.json`, and appends a
ledger entry. Does not install or register Kulla MCP servers.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO / "scripts"))

import kulla_full_install as install  # noqa: E402

KULLA = install.KULLA


def remove_project_mcp() -> None:
    mcp_path = REPO / ".mcp.json"
    if mcp_path.is_file():
        mcp_path.unlink()
        print("==> Removed .mcp.json (substrate-only; no Kulla MCP in repo)")


def append_debootstrap_ledger(ts: str) -> None:
    ledger = KULLA / "ledger" / "ledger.jsonl"
    entry = {
        "event": "kulla_debootstrap",
        "mode": "substrate-only",
        "version": "v0.13.29",
        "collection": install.COLLECTION,
        "timestamp": ts,
    }
    with ledger.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def append_working_log(ts: str) -> None:
    path = KULLA / "working-log.md"
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    if "## Entries" not in text:
        text = text.rstrip() + "\n\n## Entries\n\n"
    block = (
        f"\n### {ts[:10]} — debootstrap (substrate-only)\n\n"
        "- Refreshed peripheral substrate; root `AGENTS.md` rewritten by install script\n"
        "- Removed project `.mcp.json`; harness declares no Kulla MCP\n"
        "- Agents operate via WAKE + on-disk substrate only\n"
    )
    path.write_text(text.rstrip() + block, encoding="utf-8")


def main() -> int:
    ts = datetime.now(timezone.utc).isoformat()
    print("==> Debootstrap — Kulla substrate-only (no MCP)")
    rc = install.run_substrate_install(ts, label="debootstrap")
    if rc != 0:
        return rc
    remove_project_mcp()
    append_debootstrap_ledger(ts)
    append_working_log(ts)
    print("OK — substrate-only debootstrap complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
