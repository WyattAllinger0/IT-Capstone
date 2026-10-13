# Audit — Proposal alignment + Kulla full substrate

**Date:** 2026-10-06 (updated after full Kulla install)  
**Owner:** Orchestrator session  
**Automated verify:** `pytest tests/ -q` → **58 passed**  
**Kulla install:** `python3 scripts/kulla_full_install.py` → **Phase 5 OK** (DEVELOPER collection)

---

## Kulla substrate status

| Requirement | Status |
| ----------- | ------ |
| Verified `kulla/framework/` (v0.13.29) | Yes |
| `kulla/permissions.md` (DEVELOPER defaults) | Yes |
| `kulla/trusted-substrate.md` (framework + peripheral entries) | Yes |
| `kulla/harness-capabilities.md` | Yes |
| `kulla/update-config.md`, `working-log.md` | Yes |
| `kulla/protocols/COMPACTION_RECOVERY.md` | Yes (copy from framework) |
| `kulla/ledger/ledger.jsonl` install entry | Yes |
| Root `AGENTS.md` Kulla kernel | Yes (archive: `docs/archive/AGENTS.pre-kulla-film-stack.md`) |
| Agent-suite removed | Yes — `.cursor/rules/agent-suite.mdc` deleted; `.cursor/rules/kulla.mdc` added |
| `kulla-metrics` MCP pip install | **Skipped** — repo venv is Python 3.9; package requires **≥3.11** |
| Kulla Studio `ks-mcp` in `.mcp.json` | Registered if `/Applications/Kulla Studio.app` present |
| Cursor `user-kulla` MCP | **Broken** — config points at `/Applications/Kulla` (ENOENT); fix to Studio `ks-mcp` or reinstall MCP |

**Not the same as running Kulla Studio.** Substrate = files + WAKE discipline. Studio = optional control plane for council/fleet.

**Council review:** Could not run — MCP spawn failure. After fixing Cursor MCP to `Kulla Studio.app/Contents/MacOS/ks-mcp`, run `kulla_spawn_council_review` on this repo + audit doc.

---

## Proposal alignment (Tickets A–E)

| Ticket | Code | Acceptance |
| ------ | ---- | ---------- |
| A–E | Implemented (tabs, APIs, agent/, reporting, comparison) | Operator testing **not done** |
| F-003 | Film evaluate → Results rubric pipeline | **Open** |
| QA docs | Partial drift vs Film/Results journeys | **Open** |

Reviewer substitute verdict remains **REJECT** until operator checklist + F-003 + QA pass.

---

## Next steps

1. Fix Cursor Kulla MCP path → Kulla Studio `ks-mcp`; re-run council review.  
2. Optional: Python 3.11+ venv for `kulla-metrics` MCP.  
3. Operator manual test per [workbench-local.md](../runbooks/workbench-local.md).  
4. Fix F-003 (evaluate emits rubric_score).  
5. Register IT-Capstone in Kulla Studio projects; set `config/kulla.yaml` `project_id`.

---

## Verify

```bash
cd IT-Capstone
source .venv/bin/activate
export PYTHONPATH=src REPO_ROOT=.
pytest tests/ -q
python3 scripts/kulla_full_install.py   # re-verify substrate
./scripts/sync-events.sh
```
