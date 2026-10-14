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
| `kulla/harness-capabilities.md` | Yes (substrate-only harness) |
| `kulla/update-config.md`, `working-log.md` | Yes |
| `kulla/protocols/COMPACTION_RECOVERY.md` | Yes (copy from framework) |
| `kulla/ledger/ledger.jsonl` install entry | Yes |
| Root `AGENTS.md` Kulla kernel | Yes (archive: `docs/archive/AGENTS.pre-kulla-film-stack.md`) |
| Agent-suite removed | Yes — `.cursor/rules/agent-suite.mdc` deleted; `.cursor/rules/kulla.mdc` added |
| Substrate-only (no project Kulla MCP) | Yes — see `scripts/kulla_debootstrap.py` and [kulla-substrate.md](../runbooks/kulla-substrate.md) |

Substrate = files on disk + WAKE discipline. Workbench may log planner sessions when `KULLA_ENABLED=true`.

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

1. Operator manual test per [workbench-local.md](../runbooks/workbench-local.md).  
2. Fix F-003 (evaluate emits rubric_score).  
3. Optional: set `config/kulla.yaml` `project_id` for workbench log correlation.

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
