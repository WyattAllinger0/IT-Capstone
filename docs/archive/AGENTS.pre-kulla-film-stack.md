# IT-Capstone Film Stack — Agent instructions

Read **[`context.md`](context.md)** before changing application code, schema, or agent config.

## Agent suite (Cursor)

| When | Action |
| ---- | ------ |
| Session start | Read `context.md`, `active-plan.md`, `session-handoff.md` |
| After Build tasks | QA lane + tiered gate per `~/.cursor/skills/agent-suite/tiered-gates.md` |
| `/qa` or `run qa pass` | `~/.cursor/skills/agent-suite/ceremonies/qa-pass.md` |
| Plan mode (schema / auth / multi-module) | Dispatch `architecture-advisor` (readonly) |
| UI/copy in scope | Scoped UX review per tiered gates |
| Privacy / billing / legal surfaces | Scoped legal review per tiered gates |
| `/check` or `run pre-push check` | `~/.cursor/skills/agent-suite/ceremonies/pre-push-check.md` |
| `/sprint-start` or `run sprint start` | `~/.cursor/skills/agent-suite/ceremonies/sprint-start.md` (if ClickUp configured) |
| `/pr-summary` or `run pr summary` | `~/.cursor/skills/agent-suite/ceremonies/pr-summary.md` |
| `/sync-task` or `run sync task` | `~/.cursor/skills/agent-suite/ceremonies/sync-task.md` (Gate 67 Team Space only) |
| `/marketing-sync` or `run marketing sync` | `~/.cursor/skills/agent-suite/ceremonies/marketing-sync.md` (when `marketing_agent: enabled`) |
| Winning 1-on-1s platform behavior | Invoke `winning11s-librarian` |

Shared memory: [`.cursor/agent-memory/`](.cursor/agent-memory/) — orchestrators write; reviewers propose only.

Taxonomy registry: [agent-suite TAXONOMY.md](file:///Users/wallinger/Documents/GitHub/agent-suite/TAXONOMY.md)

## Kulla (optional)

Install substrate: `./scripts/install-kulla-framework.sh` (v0.13.29 tar + manifest in repo root). See [docs/runbooks/kulla-substrate.md](docs/runbooks/kulla-substrate.md).

When `KULLA_ENABLED=false`, planner calls go direct to Ollama via [`kulla_session.py`](src/film_pipeline/kulla_session.py). When true, the same wrapper requires `kulla/framework/` and logs to `kulla/ledger/workbench-sessions.jsonl`. Optional `config/kulla.yaml` `project_id` labels workbench session logs.

## Verify before claiming done

See `context.md` for project-specific verify commands (pytest, not npm).
