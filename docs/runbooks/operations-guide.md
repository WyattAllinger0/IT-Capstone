# Film Workbench — operations guide

Team 8 capstone: run ComfyUI on GPU hosts, drive batches from **Workbench Compare**, record events, score rubric, export CSV for slides.

- **Non-technical operator steps:** [../operator/user-guide.md](../operator/user-guide.md)
- **Dev quick start:** [workbench-local.md](./workbench-local.md)
- **5070 checklist (legacy short form):** [phase1-5070-operator.md](./phase1-5070-operator.md)
- **Spark Phase 1 runbook:** [dgx-spark-phase1.md](./dgx-spark-phase1.md) (install, production spec, OneDrive, remote access)
- **Spark short index:** [spark-ubuntu-setup.md](./spark-ubuntu-setup.md)
- **Known UX backlog:** [../backlog/workbench-operator-ux.md](../backlog/workbench-operator-ux.md)

---

## General (all hosts)

### Architecture

```mermaid
flowchart LR
  Operator[Operator browser]
  WB[Workbench 8787]
  EV[Events 8788]
  CY[ComfyUI 8188]
  Operator --> WB
  WB --> EV
  WB --> CY
  CY --> Out[output/video]
```

| Service | Port | Role |
|---------|------|------|
| ComfyUI | 8188 | Generates clips from exported API workflows |
| Events API | 8788 | SQLite store for `model_comparison`, `rubric_score`, etc. |
| Workbench | 8787 | UI: Compare batch, Usage, rubric, exports |

Set in `.env`: `COMFYUI_URL`, `EVENTS_STORE_URL`, `EVENTS_API_KEY` (same key on Workbench and Events), `FILM_STACK_PROFILE`.

### Comfy Run vs Workbench Run

| Button | Where | Purpose |
|--------|-------|---------|
| **Run** | Comfy UI | One manual clip; prove workflow; export API JSON |
| **Run comparison** | Workbench Compare | Batch over prompt set × candidates; metrics + events |

### Every session (start order)

1. ComfyUI on **8188**
2. `uvicorn film_pipeline.events_server:app --host 127.0.0.1 --port 8788`
3. `uvicorn workbench.app:app --host 127.0.0.1 --port 8787`

Open http://127.0.0.1:8787 — health should show Comfy + events store reachable. **LLM (Ollama) is optional** for Compare. **ffmpeg** is optional unless using frame tools.

### Metrics glossary

| Field | Meaning |
|-------|---------|
| **GPU s / Wall s** | End-to-end time from queue to Comfy history complete (not a CUDA profiler) |
| **VRAM MB** | Peak `nvidia-smi memory.used` while job runs (if `nvidia-smi` on PATH) |
| **Report tier** (Usage column) | Catalog label (`smoke` / `preview`) — **not** the prompt set name (`smoke_one`, `midterm`) |
| **Variant** | Prompting style from YAML or default `short` |
| **Clip s / Res** | From exported workflow metadata (frames, fps, width, height) |

Compare output filenames (automatic): `{candidate}_{prompt_set}_{index}` under Comfy `output/video/` (e.g. `wan22_midterm_0`).

### Long-form segments (Chain tab)

The **Chain** tab (top nav, after Compare) builds multi-segment clips (for example 60 s from 4 s segments).

- **Host profile** is chosen on the Chain tab itself. It is independent of the Compare tab.
- **Execution mode**: **Chain** runs segment 0 as T2V and each later segment as I2V from the prior segment's last 24 frames. **Concurrent** stages all segments at once.
- A segment is recorded as **ok** only when Comfy finished and its MP4 is on disk. Failed segments show in the manifest with `comfy_status` and `comfy_error`; a short Comfy status record (not the workflow graph) is in `segments/NNN/comfy_history.json` under the project folder.
- **`master.mp4` is built only when every segment succeeded.** If any segment fails, the manifest's `stitch_error` says why.
- **Resume:** pick an existing **project**, set **Start shot** / **Through shot** (1-based), mode **Chain**. Indices before start are kept; only `start…through` regenerate. Later shots stay preserved when through &lt; last shot (creative editing). API: `start_segment_index`, `end_segment_index`, `project_id`. Leave Through shot blank to run through the last shot. A blank Through does not mean "only the start shot." Concurrent mode ignores Start and Through and runs every segment.
- **Merge tab:** the Merge tab concatenates an ordered list of MP4s that resolve inside the repo, `data/film-projects/`, or `COMFY_OUTPUT_DIR`. Other paths, including the OneDrive folder, return 400. Output is `data/film-projects/merges/<name>.mp4`. `output_name` cannot contain a slash or start with a dot. Use when splicing takes manually after a partial regen.
- **Production scoring:** Chain tab → **Production scoring** — spreadsheet per shot (five dimensions from [`config/rubric.yaml`](../../config/rubric.yaml)), `condition=chain_production`. Acceptance: no dimension &lt; 3. **Wide CSV** columns: `project_id,shot_number,reviewer_name,narrative,visual,motion,prompt_fidelity,production_ready,notes`. Import/export on Chain tab; same file as Compare rubric: `data/eval/rubric-scores.csv`.
- Project files stay on the machine under `data/film-projects/<project_id>/`. Only Comfy `*.mp4` files are copied by the OneDrive watch script.

### Prompt queue (Compare tab)

Long unattended batches on Spark (or any GPU host):

- Enter **one prompt per line**, set **samples per prompt** (independent takes with seeds `starting_seed`, `starting_seed+1`, …).
- **Samples are not video refinement** — each run is a full new Comfy job; the previous MP4 is not used as input.
- Planned run count: `prompts × samples × candidates` (shown in the UI before **Run prompt queue**).
- Events use `prompt_set_id: custom_queue`. YAML prompt sets (`midterm`, etc.) are separate from the queue.

**Not the same as:** Film tab **retry** (agent + new prompt after evaluate), Comfy **sampler steps** inside one workflow, or future **clip refine** (upload + I2V).

### Burst runs (Burst tab)

Default workflow: [wan22-burst-t2v-workflow.md](./wan22-burst-t2v-workflow.md) (Wan 2.2 **T2V** 14B, text-only — story beats / scene changes). Optional hero-still burst: [wan22-reference-burst-workflow.md](./wan22-reference-burst-workflow.md) (`wan22_14b_i2v`).

The **Burst** tab loops a prompt queue **until you press Stop**, for building a pile of takes to sort per prompt line.

- **Takes are round-robin:** every prompt gets take N before any gets take N+1, so stopping leaves the prompts even. Seeds are `base_seed + clip ordinal`, so no take repeats.
- **One folder per prompt:** clips land in `<comfy output>/video/<run>/pNN_<slug>/`; the run index (manifest, per-prompt `clips.jsonl`, prompt text map) is under `data/film-projects/bursts/<run>/`.
- **Default (Spark):** candidate **`wan22_14b`** — each clip is **T2V from prompt text only**; reference fields are ignored. Use **`wan22_14b_i2v`** only when you want every take locked to one hero still.
- **Stop behavior:** `drain` lets in-flight clips finish (default), `interrupt` abandons them. Stop is `POST /api/jobs/{job_id}/stop`; closing the browser does not stop a run.
- **Safety rails:** optional `max_iterations` / `max_clips` caps, and the run aborts itself after 6 consecutive failures.
- Events use `prompt_set_id: burst_run` with `burst_run_id`, `prompt_index`, and `iteration`, so burst takes appear in Usage and the Phase 1 CSV.
- Spark runs 3 clips at once (`comparison_parallelism`, Wan instances on 8188 / 8191 / 8192). Check live `clips_per_hour` in the tab before leaving a long run unattended.

### Prompt sets

[`config/comparison-prompts.yaml`](../../config/comparison-prompts.yaml):

| Set | Use |
|-----|-----|
| `smoke_one` | Wiring (1 prompt) |
| `midterm` | 3 prompting styles, seed 101 |
| `capstone_triplet` | Fuller Phase 1 |

### Rubric

Dimensions in [`config/rubric.yaml`](../../config/rubric.yaml). On **Compare**: click **Score** on a row, enter all five dimensions, **Save all** with **reviewer name**. Mean rubric averages dimension scores for that **comparison event id** (deduped per reviewer).

### Exports

| Button | File |
|--------|------|
| **Export Phase 1 CSV** | Compare → `phase1-comparison.csv` |
| **Export report CSV** | Results tab |

### Central events / spool

Point all team machines at the same `EVENTS_STORE_URL` + `EVENTS_API_KEY` (Tailscale recommended). Drain offline spool: `./scripts/sync-events.sh`.

---

## 5070 (Windows, RTX 5070 12 GB)

### Paths

| What | Path |
|------|------|
| Comfy launcher | `C:\AI\ComfyUI\run_nvidia_gpu.bat` |
| Comfy app root | `C:\AI\ComfyUI\ComfyUI\` |
| Models | `C:\AI\film-models\{diffusion_models,text_encoders,vae}` |
| Workflows (repo) | `workflows\wan21\t2v_13b_smoke.json`, `workflows\wan22\ti2v_5b_smoke.json` |

Use `extra_model_paths.yaml` in Comfy app root pointing at `C:/AI/film-models/`.

### Model download (HF)

From repo venv: `.venv\Scripts\hf.exe` — see [workbench-local.md](./workbench-local.md) or `scripts/download-wan-5070.ps1`.

### POC generation settings (both models — identical)

| Setting | Value |
|---------|--------|
| Resolution | 832 × 480 |
| Frames | 101 |
| FPS | 24 |
| Steps | 30 |
| CFG | 6 |

Export **Save (API Format)** after tuning. Positive CLIP node title must contain **Positive**.

### Phases 1–5 (one-time)

1. Venv + `.env` + Comfy + weights  
2. UI proof runs (Wan 2.1 T2V 1.3B, Wan 2.2 5B TI2V — not 14B templates)  
3. Export API workflows to repo paths  
4. Start three services  

### Phase 6 — Midterm batch

Compare → profile **5070** → prompt set **midterm** → candidates **wan21 + wan22** → **Run comparison** (6 jobs; leave tab open until completed) → **Refresh results**.

### Phase 7 — Rubric

**Score** each show clip; all dimensions; **reviewer name** per submit.

### Phase 8 — Packaging

Export Phase 1 CSV; collect clips from Comfy `output\video\`; slide note: 5070 substitutes for proposal 4090; Spark for LTX/Hunyuan.

**5070 candidates:** `wan21`, `wan22` only.

---

## DGX Spark (Ubuntu)

### Profile

`.env`: `FILM_STACK_PROFILE=spark`. Phase 1 midterm candidates: **ltx23**, **hunyuan**, **wan22_14b** (Wan 2.2 T2V **14B** — not the 5B TI2V used on 5070).

### Production spec

Spark comparison runs use [`config/spark-generation-spec.yaml`](../../config/spark-generation-spec.yaml) (default **1280×720**, 121 frames @ 24 fps, **40** steps, CFG **6.5**). 5070 consumer POC remains **832×480**, 30 steps, CFG 6.

### Operations

Same Compare flow as 5070: prompt set **midterm**, shared `EVENTS_STORE_URL` to merge team events, export Phase 1 CSV and merge with frozen 5070 export.

### Install and remote access

Follow [dgx-spark-phase1.md](./dgx-spark-phase1.md) (Comfy, models, OneDrive `team-output`, SSH tunnels from Mac).

---

## Troubleshooting

| Symptom | Check |
|---------|--------|
| 502 on Compare | Comfy down; wrong `COMFYUI_URL` |
| 401 on events | `EVENTS_API_KEY` mismatch — restart Events + Workbench after `.env` change |
| Empty VRAM | `nvidia-smi` on PATH |
| Placeholder workflow | Re-export API format from Comfy |
| Tier “preview” on smoke_one | Expected for wan22 — see Report tier glossary |
