---
last_mapped_at: 2026-11-09
mapped_from_commit: c7185bac069dfa2f7edbc5c6cfb45647a7e77cd8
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

## Flow WB-5 — Chain segment run and resume

**Sunny path**

1. Operator opens the Chain tab.
2. New run: mode Concurrent or Chain, leave Through blank, Run segment batch. The page does not send `end_segment_index`. The server runs every segment from the target duration.
3. `master.mp4` is written only when every segment is ok.
4. Resume: pick a project, mode Chain, set Start shot and Through shot, Run. Only that range regenerates. Shots after Through stay, and the manifest gets `continuity_warnings` when Through is not the last shot.

**Rainy path**

- Concurrent plus a partial range (start > 0 or end before the last shot) returns 400 and does not create a job.
- Chain resume with no existing project and start > 0 is rejected.
- A failed segment sets `stitch_error` and does not build `master.mp4`.
- A failed retry of a shot that was already ok keeps the previous `output_path`.

**Code anchors:** `workbench/static/app.js` (segment run handler), `workbench/app.py` (`api_film_segment_run`), `src/film_pipeline/segment_run.py`, `src/film_pipeline/segment_manifest.py`.

## Flow WB-6 — Merge clips

**Sunny path**

1. Operator opens the Merge tab.
2. Paths must sit in the repo, the projects directory, or the Comfy output directory.
3. POST `/api/film/merge` writes `data/film-projects/merges/<name>.mp4`.
4. Load OK segments fills the box from a chain project's ok rows only.

**Rainy path**

- Fewer than 2 clips, a path outside the allowed roots, or an `output_name` with a slash or a leading dot returns 400.
- More than 64 clips is rejected.
- ffmpeg missing returns 503.

**Code anchors:** `workbench/static/index.html` (`#panel-merge`), `workbench/app.py` (`api_film_merge`), `src/film_pipeline/video_merge.py`.
