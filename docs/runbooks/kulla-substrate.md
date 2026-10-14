# Kulla substrate — full install (v0.13.29)

Release: [v0.13.29](https://github.com/MOMUS-DEV/kulla/releases/tag/v0.13.29)

Artifacts in repo root: `kulla-framework-v0.13.29.tar`, `kulla-framework-v0.13.29.manifest.json`

## Substrate-only operation

This repo uses **on-disk Kulla substrate only** — WAKE, permissions, working log, and framework under `kulla/`. There is no project `.mcp.json` and install scripts do not register Kulla MCP servers.

## Full install (required)

```bash
cd /path/to/IT-Capstone
python3 scripts/kulla_full_install.py
```

This runs:

1. Tarball verification (`verify_release.py`)
2. Framework tree at `kulla/framework/`
3. DEVELOPER collection peripheral substrate: `permissions.md`, `trusted-substrate.md`, `harness-capabilities.md`, `update-config.md`, `working-log.md`, `protocols/COMPACTION_RECOVERY.md`
4. Kulla kernel in root `AGENTS.md` (prior film-stack agent instructions archived under `docs/archive/`)
5. Phase 5 automated checks (framework integrity + required paths)

Agents **WAKE** on [WAKE.md](../../kulla/framework/protocols/WAKE.md).

## Debootstrap (refresh substrate-only)

```bash
python3 scripts/kulla_debootstrap.py
```

Refreshes peripheral substrate, rewrites root `AGENTS.md`, updates harness for substrate-only Cursor, removes `.mcp.json`, and logs to `kulla/ledger/ledger.jsonl`.

## Workbench integration

```bash
# .env
KULLA_ENABLED=true
```

Planner/VLM calls use [kulla_session.py](../../src/film_pipeline/kulla_session.py) → `kulla/ledger/workbench-sessions.jsonl` when enabled.

Optional `config/kulla.yaml` `project_id` is a local label for workbench session logs (not fleet registration).

## Re-install

```bash
python3 scripts/kulla_full_install.py
```

## Health

`GET http://127.0.0.1:8787/api/health` → `kulla_substrate_installed`, `kulla_framework_version`.
