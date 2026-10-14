# Phase 1 — 5070 operator checklist (human steps)

Complete the **agent slice** is already in the repo (catalog, midterm prompts, metrics, Compare UI). You run everything below on the **5070 PC** unless noted.

**Full operations guide (phases 6–8, metrics, rubric):** [operations-guide.md](./operations-guide.md). **UX backlog:** [../backlog/workbench-operator-ux.md](../backlog/workbench-operator-ux.md).

**POC settings (both Wan exports):** 832×480, 101 frames, 24 fps, 30 steps, CFG 6.

## A. One-time setup (5070)

- [ ] **Python venv** (if not done):  
  `python -m venv .venv` → `.\.venv\Scripts\Activate.ps1` → `pip install -r requirements.txt`
- [ ] **`.env`**: copy `.env.example` → `.env`; set `FILM_STACK_PROFILE=5070`, `COMFYUI_URL=http://127.0.0.1:8188`, `EVENTS_API_KEY` (long random string)
- [ ] **ComfyUI** at `C:\AI\ComfyUI` (RTX 50 / Blackwell capable build)
- [ ] **Models** under `C:\AI\film-models` (Wan 2.2 repack + Wan 2.1 1.3B) — see [workbench-local.md](./workbench-local.md)
- [ ] **Export workflows** from Comfy UI (API format) over:
  - `workflows/wan21/t2v_13b_smoke.json`
  - `workflows/wan22/ti2v_5b_smoke.json`  
  Positive CLIP node title should contain `Positive`.
- [ ] **Prove in Comfy UI**: one successful clip per model before using Workbench.

## B. Every session (5070)

Start in order (three terminals, venv active, `PYTHONPATH=src`, `REPO_ROOT=.`):

1. ComfyUI listening on **8188**
2. `uvicorn film_pipeline.events_server:app --host 127.0.0.1 --port 8788`
3. `uvicorn workbench.app:app --host 127.0.0.1 --port 8787`

Open http://127.0.0.1:8787 → **GET /api/health** via UI indicators: Comfy + events store green.

## C. Comparison runs (automated batch)

| Step | Action |
|------|--------|
| 1 | **Compare** → profile **5070** → **smoke_one** → **wan21** only → **Run comparison** |
| 2 | Confirm **Usage**: one `model_comparison`, outcome `ok`, wall seconds present |
| 3 | **midterm** prompt set → check **wan21** + **wan22** → **Run comparison** (wait for job to finish) |
| 4 | **Refresh results** — check VRAM MB, clip s, resolution columns (VRAM empty if `nvidia-smi` missing) |
| 5 | **Export Phase 1 CSV** — save for midterm deck |

**Not one click across hosts:** Spark tomorrow = repeat Compare with profile **spark** and Spark Comfy URL; use shared `EVENTS_STORE_URL` to merge events.

## D. Rubric (manual quality)

For each generated clip (proposal: four core criteria — visual, character, prompt adherence, story continuity):

1. On **Compare**, click **Score** on the row (fills event id + prompt id).
2. Submit **one dimension at a time** (repeat for each criterion); use iteration `1` for reviewer 1, `2` for a second teammate if available.
3. **Refresh results** — mean rubric column updates per **comparison event id** (Wan 2.1 vs 2.2 stay separate).

Optional: **Results** tab rubric form with `comparison_event_id` in API (Compare form is easier).

## E. Midterm deliverables mapping

| Deliverable | Source |
|-------------|--------|
| Working local video | Comfy + Compare runs |
| Example clips | `C:\AI\film-models\output` + event `output_path` |
| Model comparison table | Compare UI + **Export Phase 1 CSV** |
| Time + peak memory | Auto on events (`wall_seconds`, `vram_peak_mb`) |
| Prompting A/B | `midterm` set (3 styles) |
| Token logs | Phase 2 / Film tab when LLM runs; video-only path uses GPU seconds in Usage |
| Hardware note vs PDF | Slide bullet: 5070 replaces unavailable 4090; Spark for LTX/Hunyuan |

## F. Spark leg (when hardware ready)

**5070 midterm is frozen** — do not rerun Compare on 5070 unless methodology changes.

Follow **[dgx-spark-phase1.md](./dgx-spark-phase1.md)** (install, production spec, OneDrive, remote access).

- [ ] Comfy + weights on Spark (LTX, Hunyuan, Wan 2.2 **14B** T2V)
- [ ] Workbench + Events on Spark; team access via VPN/SSH tunnel
- [ ] `.env`: `FILM_STACK_PROFILE=spark`, shared `EVENTS_STORE_URL` + `EVENTS_API_KEY`
- [ ] Compare → **midterm** → **ltx23**, **hunyuan**, **wan22_14b**
- [ ] Score + export; merge with **frozen** 5070 CSV for final Phase 1 selection

## G. Done criteria (5070 leg)

- [ ] Real workflows (not placeholders)
- [ ] smoke_one + midterm batches recorded
- [ ] Phase 1 CSV exported with timings and VRAM where available
- [ ] Rubric on at least midterm clips you will show
- [ ] Team briefed: Spark completes LTX/Hunyuan per adapted Phase 1 plan
