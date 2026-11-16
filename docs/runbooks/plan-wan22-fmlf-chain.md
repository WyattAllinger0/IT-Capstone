# Plan: Wan 2.2 14B FMLF chain (1 s tail → multi-frame refs)

**Status:** Repo wiring done (config, manifest `chain_conditioning`, lint, tests, workbook Part 2c). **Replace** [`workflows/wan22/i2v_14b_fmlf_chain.json`](../../workflows/wan22/i2v_14b_fmlf_chain.json) on Spark with your real Comfy API export before relying on output quality.  
**Related:** [wan22-chain-workflow-workbook.md](./wan22-chain-workflow-workbook.md) (Part 2c — operator steps), [spark-parallel-deploy.md](./spark-parallel-deploy.md).

---

## Goal

Use **ComfyUI-Wan22FMLF** (`WanMultiFrameRefToVideo`) in the **chain I2V** path so each segment after the first conditions on **~1 s of prior context** (24 frames) as **structured references**, not only a single last frame—while keeping **Workbench** behavior: queue N prompts in **Chain** mode; **one** `tail_24f.mp4` inject per segment; no manual uploads between segments.

**User flow:** **Chain** tab (top nav) → mode **Chain** → N prompt lines → Run segment batch. Seg 0 = T2V; seg 1+ = I2V graph below + injected tail path.

---

## Why this fits

| Piece | Role |
|-------|------|
| [segment_tail.py](../../src/film_pipeline/segment_tail.py) | ffmpeg last N frames → `tail_24f.mp4` (N = `chain_tail_frame_count`, default 24) |
| [_inject_tail_media](../../src/film_pipeline/comfy_client.py) | Injects absolute path into first loader titled `Tail ReferenceVideo` (or fallbacks) |
| Comfy graph | VHS loads MP4 → **24 IMAGE** batch → FMLF with **start-anchored** `ref_positions` (frames 0…23), not auto-spread across full 96 frames |

**No** 24 separate Workbench uploads if the graph unpacks **one** tail video inside Comfy.

---

## Architecture

```mermaid
flowchart TB
  subgraph workbench [Workbench chain]
    T2V[Seg0 T2V]
    Tail[ffmpeg tail_24f.mp4]
    Inj[inject path]
    I2V[Seg1plus I2V FMLF]
    Stitch[stitch master.mp4]
    T2V --> Tail --> Inj --> I2V
    I2V --> Stitch
  end
  subgraph comfy [i2v_14b_fmlf_chain.json]
    LV[VHS Tail ReferenceVideo]
    Split[24 frames to IMAGE batch]
    FMLF[WanMultiFrameRefToVideo]
    I2Vstack[Wan 2.2 I2V high or low]
    LV --> Split --> FMLF --> I2Vstack
  end
  Inj --> LV
```

---

## Phase 0 — Spark / Comfy (operator)

| Step | Action |
|------|--------|
| 0.1 | Clone [ComfyUI-Wan22FMLF](https://github.com/wallen0322/ComfyUI-Wan22FMLF) into `ComfyUI/custom_nodes/`, install `requirements.txt`, restart Comfy |
| 0.2 | Confirm **Video Helper Suite** (VHS) for Load Video + frame split |
| 0.3 | Same weights as current chain: Wan 2.2 **I2V** high/low, UMT5, Wan 2.1 VAE |
| 0.4 | Workbench and Comfy on **same host** (or shared path) so injected **absolute** paths to `data/film-projects/.../tail_24f.mp4` resolve from Comfy |

---

## Phase 1 — Build and export workflow (operator)

**Output file:** `workflows/wan22/i2v_14b_fmlf_chain.json` (create on Spark; commit when stable).

1. Start from Comfy template **Wan 2.2 14B Image-to-Video** (official); ensure **I2V** checkpoints, not T2V.
2. Add **VHS** video loader; set node title **`Tail ReferenceVideo`**; leave path empty in saved JSON.
3. Wire loader → nodes that output **exactly 24** frames as IMAGE batch (match `chain_tail_frame_count` / 1 s @ 24 fps).
4. Replace conditioning path with **`WanMultiFrameRefToVideo`**:
   - `ref_images` ← 24-frame batch
   - `length` = **96** (4 s @ 24 fps), `width` × `height` = **1280** × **720**
   - **`ref_positions`**: **start-anchored** (e.g. indices `0`–`23` or equivalent ratios near 0.0)—**not** empty auto-spread if goal is segment-to-segment continuity
   - Tune `ref_strength_*` / motion; freeze in export
5. Positive CLIP node title must include **`Positive`** (Workbench inject).
6. Keep SaveVideo / VHS combine; output under `video/seg_XXX` pattern.
7. Manual test: load a test `tail_24f.mp4`, queue, verify output.

**Template note:** Comfy has no official “FMLF chain” template; you extend the official I2V graph or adapt community examples from the FMLF repo.

Document node titles and `ref_positions` rationale in workbook **Part 2c** (see Phase 4).

---

## Phase 2 — Repo config (optional but recommended)

| Change | Location |
|--------|----------|
| Point chain I2V at FMLF export | [`config/profiles/spark.yaml`](../../config/profiles/spark.yaml) `segment_defaults.chain_i2v_workflow: workflows/wan22/i2v_14b_fmlf_chain.json` |
| Optional A/B | Second profile key or env: `chain_i2v_workflow` = standard `i2v_14b_chain.json` vs FMLF path |
| Manifest clarity | [`segment_run.py`](../../src/film_pipeline/segment_run.py): `chain_conditioning: fmlf_24f_video` when FMLF path is active (detect by filename or explicit profile field) |

**Injection:** Reuse existing `_inject_tail_media`—**no change** if `Tail ReferenceVideo` remains the first matching loader.

**Deferred:** `_inject_fmlf_ref_positions` if positions must vary per job—bake into JSON first.

---

## Phase 3 — Validation

| Check | Criteria |
|-------|----------|
| Smoke | Chain, 3 prompts, 12 s total; seg 1–2 use `tail_24f.mp4`; job completes |
| A/B | Same prompts: `i2v_14b_chain.json` (last frame) vs FMLF export—team rubric on cut smoothness |
| Scale | 15 segments × 4 s → 60 s; `master.mp4` stitches; log wall time and VRAM |
| Admission | If VRAM peak rises, update [`config/model-catalog.yaml`](../../config/model-catalog.yaml) `wan22_14b.vram_hint_gb` or reduce ref count in graph |

---

## Phase 4 — Docs, lint, tests (repo)

| Item | Detail |
|------|--------|
| Workbook | New **Part 2c** in [wan22-chain-workflow-workbook.md](./wan22-chain-workflow-workbook.md): FMLF graph contract, `ref_positions`, link this plan |
| Runbook | Link from [spark-parallel-deploy.md](./spark-parallel-deploy.md) |
| Lint | Extend [`scripts/lint-workflow-export.py`](../../scripts/lint-workflow-export.py) for FMLF export: require `Tail ReferenceVideo` + `WanMultiFrameRefToVideo` (class_type) when file name matches `*fmlf*` |
| Tests | Fixture workflow + `test_inject_tail_media` hits titled loader; optional profile resolves FMLF path |

**Verify:** `pytest tests/ -q`, `python -m compileall src/film_pipeline workbench`, `./scripts/sync-events.sh`.

---

## Phase 5 — Out of scope (follow-ups)

- ~~Continue / regenerate a shot range inside an existing project~~ (shipped: Chain tab resume with `start_segment_index` / `end_segment_index`). Adding segments past the existing count (append) is not shipped; the API rejects a mismatched `segment_count`.
- Comfy `/upload/image` batch (fallback if absolute paths fail)
- Crossfade at stitch
- FMLF + **concurrent** segment mode (chain only for continuity)

---

## Effort (rough)

| Area | Time |
|------|------|
| Spark: FMLF install + graph + export | 0.5–1 day (tuning refs) |
| Repo: config, docs, lint, tests | ~0.5 day |
| A/B + 60 s run | ~0.5 day GPU wall |

---

## Risks and mitigations

| Risk | Mitigation |
|------|------------|
| Auto-spread refs across 96 frames | **Start-anchor** `ref_positions` in export |
| Slower segments / higher VRAM | Measure; adjust hint or ref count |
| Comfy/node version drift | Pin Comfy + FMLF commit; lint workflow in CI |
| Continuity still imperfect | Keep standard `i2v_14b_chain.json` as fallback |

---

## Execution checklist (when approved)

- [ ] Phase 0 complete on Spark
- [ ] Phase 1: `i2v_14b_fmlf_chain.json` exported and manual-tested
- [ ] Phase 2: `spark.yaml` (and manifest tag if implemented)
- [ ] Phase 3: smoke + optional A/B + 60 s scale
- [ ] Phase 4: workbook, runbook, lint, tests, verify commands green
