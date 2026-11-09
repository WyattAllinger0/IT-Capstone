---
id: working-log
guid: bd9c3d8d-9f3f-4414-ac7a-7d0a9d682142
node_type: working_memory
---

# Working log

Install completed: 2026-10-14T20:02:14.229210+00:00

## Entries

### 2026-11-09 — Chain production scoring

- `chain_scoring.py`; Chain tab spreadsheet + CSV import/export; APIs `chain-results/*`; `generation_event_id` on manifest segments; tests → 116 passed

### 2026-11-09 — Chain resume + Merge tab

- `segment_run.py`: `start_segment_index` / `end_segment_index`, manifest merge, preserve tail segments, archive on overwrite, `continuity_warnings`; `segment_manifest.py`, `video_merge.py`
- Workbench: Chain project picker, shot start/through, status grid; **Merge** tab + `GET /api/film/segment-projects`, `POST /api/film/merge`
- Verify: `pytest tests/ -q` (111 passed), `compileall`, `sync-events.sh`

### 2026-11-08 — Segment failure honesty, history on OneDrive, Chain tab

- `segment_run.py`: a segment is `ok` only when Comfy history has no error and the MP4 exists; errored or file-less segments write `comfy_status` / `comfy_error` to the manifest and `segments/NNN/comfy_history.json`; HTTP 400 bodies kept; stitch refused unless every segment succeeded and every file is on disk (`stitch_error`)
- `comfy_client.py`: `history_failure()`; `generate_for_candidate_with_workflow` ledger outcome is `error` on Comfy failure. Not yet changed: the single-clip generator and the older comparison helper still log `ok` on Comfy errors
- Poll interval default and `spark.yaml` → 5 s; Health is a collapsible `<details>` with a summary line; Long-form segments moved from Compare to a new **Chain** tab (own host-profile select); docs updated (workbook, spark-parallel-deploy, plan-wan22-fmlf-chain, user-guide, operations-guide, process-flows)
- Tests: `tests/test_segment_failure.py` (8 new) → 106 passed

### 2026-11-06 — Workbench: apt lock + FMLF wiring detail

- `wan22-chain-workflow-workbook.md`: PackageKit apt-lock note; Part 2c — Load Video vs VHS, FMLF install, concrete tail→24 frames→WanMultiFrameRefToVideo pattern; VHS `cv2` / OpenCV install step; Part 2c §D manual graph table (topology from `Wan22FMLF-1109update.json`)

### 2026-11-06 — Wan FMLF chain (repo)

- `config/profiles/spark.yaml` → `chain_i2v_workflow: workflows/wan22/i2v_14b_fmlf_chain.json`; manifest includes `chain_i2v_workflow` + `chain_conditioning` (`fmlf_24f_video` / `tail_24f` / `single_frame_fallback`)
- `segment_workflow.py`, `comfy_workflow_lint.py`; placeholder `workflows/wan22/i2v_14b_fmlf_chain.json`; workbook Part 2c + plan doc status
- Verify this session: `pytest tests/ -q`, `python -m compileall src/film_pipeline workbench`, `./scripts/sync-events.sh`

### 2026-10-26 — Spark parallel Compare + segment runs

- Parallel Compare executor (thread pool, per-URL locks, memory admission), Comfy pool config in `spark.yaml`, segment chain/concurrent API + UI
- Runbook: `docs/runbooks/spark-parallel-deploy.md`; peer review [ab23cbb4-7a2e-41c9-afe1-603017713e4d] — admission math, `COMFY_OUTPUT_DIR`, singleton gate addressed
- Re-review fixes: admission before url lock, singleton gate test, COMFY_OUTPUT_DIR resolve, segment/concurrent tests → 92 passed

### 2026-10-14 — debootstrap (substrate-only)

- Refreshed peripheral substrate; root `AGENTS.md` rewritten by install script
- Removed project `.mcp.json`; harness declares no Kulla MCP
- Agents operate via WAKE + on-disk substrate only

### 2026-10-14 — DGX Spark Phase 1 runbook

- Added `docs/runbooks/dgx-spark-phase1.md`, `config/spark-generation-spec.yaml`, catalog `wan22_14b`; cross-linked operator docs

### 2026-10-14 — Compare queue + rubric UI (plan items 4 & 5)

- Shipped prompt queue batch (`/api/comparison/queue-run`, Compare tab) and 5-dimension rubric batch/retrieve/delete on Compare
- Rubric merge: CSV overrides events; `data/eval/rubric-suppressions.json` on delete
- Verify: `pytest tests/ -q` → 74 passed; peer review [bf175979-3465-4429-9c84-9cf4957f89c6] — F-001/F-002 addressed; F-004–F-006 outstanding (auth on delete, async test gap, queue banner UX)
