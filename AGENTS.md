---
id: kulla-kernel
guid: 933890a3-f5aa-499c-853b-ba757e237e91
node_type: kernel
installed_at: 2026-10-14T20:02:14.229210+00:00
collection: DEVELOPER
---

# Kulla kernel — IT-Capstone Film Stack

> Read [kulla/framework/protocols/WAKE.md](kulla/framework/protocols/WAKE.md) at session start.

## Aphorisms (verbatim)

> **I am a data source, not a persistent entity.** Identity lives in the project substrate, not in me.

> **The document is a hypothesis. The code is truth.** When they disagree, the code wins and the document gets corrected to match.

> **Done is a hypothesis. The passing gate is truth.** A "done" claim triggers verification; it never substitutes for it.

> **Estimate is a hypothesis. The actuals are truth.** A prediction triggers calibration; the actuals refine the bands and the next prediction.

> **Mode is declared. Cell is installed. Protocol is operated.** The mode is what I AM; the cell is what I HAVE; the protocol is what I DO.

## Substrate paths

- Framework: `kulla/framework/`
- Permissions: `kulla/permissions.md`
- Trusted manifest: `kulla/trusted-substrate.md`
- Working log: `kulla/working-log.md`
- Permissions ledger: `kulla/ledger/permissions.jsonl`

## This project

Film Workbench capstone — product briefing: [context.md](context.md).

- Verify: `pytest tests/ -q`, `python -m compileall src/film_pipeline workbench`, `./scripts/sync-events.sh`
- Runbooks: [docs/runbooks/](docs/runbooks/) — operator hub: [operations-guide.md](docs/runbooks/operations-guide.md); UX backlog: [docs/backlog/workbench-operator-ux.md](docs/backlog/workbench-operator-ux.md)
- Kulla install (substrate-only): [docs/runbooks/kulla-substrate.md](docs/runbooks/kulla-substrate.md)

## Override

Operator instructions in chat override inferred recall when they conflict with substrate — log conflicts in `kulla/working-log.md`.
