---
last_mapped_at: 2026-10-06
mapped_from_commit: cf41c0ffbef01d5233b49e131bae182b538d09a1
mapper: qa-flow-cartographer
flow_stale_after_days: 21
---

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

## Flow WB-4 — Model comparison batch

**Roles:** operator (local Workbench; no auth gate).

**Routes / entry:** Workbench `:8787` → **Compare** tab; `GET /api/comparison/prompt-sets`; `POST /api/comparison/run`; `GET /api/comparison/results`.

**Sunny path**

1. Operator opens **Compare** → UI loads profiles, prompt sets, and profile-filtered candidates (`workbench/static/app.js`: `loadCompareTab`, `GET /api/profiles`, `/api/comparison/prompt-sets`, `/api/candidates?profile=…`).
2. Operator selects host profile, prompt set (`config/comparison-prompts.yaml`), and one or more candidates (`config/model-catalog.yaml`).
3. **Run comparison** → `POST /api/comparison/run` with `{ profile, candidate_ids, prompt_set_id }`; `jobs.create_job(kind="comparison")` then `comparison.run_comparison_batch` (sync by default).
4. Batch pings ComfyUI; for each `(candidate, prompt, seed)` → `comfy_client.generate_for_candidate` → `ledger.emit_model_comparison` (`event_type: model_comparison`, condition `comparison`).
5. UI prints job JSON summary; refreshes comparison results table and **Usage** ledger (`model_comparison` rows with wall/GPU seconds and candidate id).
6. **Refresh results** → `GET /api/comparison/results` → `comparison.comparison_result_rows` (events store + rubric mean when scene id matches prompt id).

**Rainy path**

- No candidate checked → client message before POST.
- Candidate not allowed for profile, unknown prompt set, or empty `candidate_ids` → 400 (`ValueError` in `workbench/app.py`).
- ComfyUI unreachable → 502 (`ComfyUnavailableError`).
- Single sub-run workflow/HTTP failure → batch continues; failed sub-run still emits `model_comparison` with `outcome: failed`.
- Events API unreachable when loading results → 502 on `/api/comparison/results`.

**Code anchors:** `workbench/static/index.html` (`#panel-compare`, `#panel-chain` for long-form segments), `workbench/app.py` (`api_comparison_*`), `src/film_pipeline/comparison.py`, `src/film_pipeline/ledger.py` (`emit_model_comparison`), `src/film_pipeline/comfy_client.py`, `src/film_pipeline/jobs.py`.
