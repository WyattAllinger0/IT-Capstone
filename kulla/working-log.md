---
id: working-log
guid: bd9c3d8d-9f3f-4414-ac7a-7d0a9d682142
node_type: working_memory
---

# Working log

Install completed: 2026-10-14T20:02:14.229210+00:00

## Entries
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
