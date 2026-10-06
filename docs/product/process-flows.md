# Process flows — Film Workbench (Phase 1)

## Flow WB-1 — Smoke generate

1. Operator opens Workbench UI (`:8787`).
2. Select **host profile** (5070, 4090, mac, spark) → tier list filtered.
3. Select **Wan tier** (e.g. preview).
4. Enter prompt → **Smoke generate**.
5. Workbench calls ComfyUI `/prompt` with workflow from `workflows/`.
6. `ledger.emit` writes spool → POST Events API (`video_gen` row).
7. UI refreshes usage table from central store.

## Flow WB-2 — Agent plan + clip (Kulla optional)

1. Operator enters story **idea** → **Plan + clip**.
2. `kulla_session` wraps Ollama chat (no-op when `KULLA_ENABLED=false`).
3. `ledger.emit` records `llm_call` tokens.
4. Scene prompt fed to ComfyUI smoke path (Flow WB-1 step 5–7).

## Flow WB-3 — Offline spool sync

1. Events API unreachable → events remain in `data/spool/pending/`.
2. Operator runs `./scripts/sync-events.sh` when API is back.
3. Server dedupes by `event_id`; spool files ACK only after 201/200 duplicate.
