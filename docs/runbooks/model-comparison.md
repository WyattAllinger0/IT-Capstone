# Model comparison batch (operator)

Software path: Workbench **Compare** tab → `POST /api/comparison/run`. CI does not run ComfyUI on GPUs.

**Hardware (Team 8):** RTX **5070** (12 GB) for dev and Wan 1.3B / 5B; **DGX Spark** for LTX-2.3, Hunyuan, and large Wan tiers. The proposal PDF still mentions RTX 4090; document **5070 as the actual consumer host** in slides and memos.

## Prerequisites

1. ComfyUI on the GPU machine (`COMFYUI_URL`, default `:8188`).
2. Events API (`:8788`) and Workbench (`:8787`) — see [workbench-local.md](./workbench-local.md).
3. Real workflow JSON under `workflows/` (export API format from ComfyUI; not placeholders).
4. `.env` with `FILM_STACK_PROFILE=5070` on the 5070 PC (or `spark` on Spark).

## Automated vs manual

| Step | Who |
|------|-----|
| Loop candidates × prompts × seeds, Comfy queue/wait, emit `model_comparison` | **Workbench** (Run comparison) |
| Wall time, peak VRAM (`nvidia-smi` poll), clip metadata from workflow | **Workbench** |
| Refresh Compare table, **Export Phase 1 CSV** | **Workbench** |
| Install Comfy, download weights, export workflows, start 3 services | **Operator** |
| Watch clips, rubric scores (Score button on Compare row) | **Operator** (+ 2nd reviewer if available) |
| Spark leg: second **Run comparison** with profile `spark` | **Operator** on Spark |

## Candidates by profile

Edit [`config/model-catalog.yaml`](../../config/model-catalog.yaml):

| Profile | Candidates |
|---------|------------|
| `5070` | `wan21`, `wan22` |
| `spark` | `ltx23`, `hunyuan`, `wan22_14b` (Phase 1 production); `wan21` / `wan22` (5B) optional for wiring only |

## Prompt sets

[`config/comparison-prompts.yaml`](../../config/comparison-prompts.yaml):

| Set | Use |
|-----|-----|
| `smoke_one` | Wiring check (1 prompt) |
| `midterm` | 3 styles × 1 seed — midterm demo |
| `capstone_triplet` | 2 scenes × 3 seeds — fuller Phase 1 |

Per-prompt `prompting_variant` in YAML overrides the Compare dropdown for that prompt.

## Run on 5070 (PowerShell)

```powershell
cd C:\Users\walli\IT-Capstone
.\.venv\Scripts\Activate.ps1
$env:PYTHONPATH="src"
$env:REPO_ROOT="."

# Terminal 1
uvicorn film_pipeline.events_server:app --host 127.0.0.1 --port 8788

# Terminal 2
uvicorn workbench.app:app --host 127.0.0.1 --port 8787
```

ComfyUI on `:8188`. Open http://127.0.0.1:8787 → **Compare**.

1. Profile **5070** → prompt set **smoke_one** → candidate **wan21** only → **Run comparison** → check Usage for one `ok` row.
2. Prompt set **midterm** → **wan21** + **wan22** → **Run comparison** (async; may take a long time).
3. Click **Score** on each row → submit rubric per dimension (or use Results tab with `comparison_event_id`).
4. **Export Phase 1 CSV** for slides.

## Run on Spark (when available)

Same repo; `FILM_STACK_PROFILE=spark`. Point all machines at the same `EVENTS_STORE_URL` (Tailscale) so 5070 and Spark rows merge.

Compare → profile **spark** → candidates **ltx23**, **hunyuan**, **wan22_14b** → prompt set **midterm** (9 jobs) → Run → score → export. Use production spec in [`config/spark-generation-spec.yaml`](../../config/spark-generation-spec.yaml). Full steps: [dgx-spark-phase1.md](./dgx-spark-phase1.md).

## API (optional)

```powershell
curl -s -X POST http://127.0.0.1:8787/api/comparison/run `
  -H "Content-Type: application/json" `
  -d '{"profile":"5070","candidate_ids":["wan21","wan22"],"prompt_set_id":"midterm","async_job":true}'
```

Export: `GET http://127.0.0.1:8787/api/comparison/export.csv`

## Troubleshooting

| Symptom | Check |
|---------|--------|
| HTTP 502 on run | `GET /api/health` → `comfyui: false` |
| Missing workflow | Export JSON into `workflows/` |
| Empty VRAM column | `nvidia-smi` on PATH; run Comfy on same machine as workbench |
| Same rubric on wan21 and wan22 | Score with **comparison event id** (Compare → Score), not prompt id alone |
| Empty rubric column | Score clip, refresh results |

Full operator checklist: [phase1-5070-operator.md](./phase1-5070-operator.md).
