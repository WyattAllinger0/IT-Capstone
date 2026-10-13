# Model comparison batch (operator)

Software path: Workbench **Compare** tab → `POST /api/comparison/run`. The agent and CI **do not** run ComfyUI on lab GPUs.

## Prerequisites

1. ComfyUI running on the GPU host (`COMFYUI_URL`, often `:8188`).
2. Workbench + Events API running ([workbench-local.md](./workbench-local.md)).
3. Real workflow JSON under `workflows/` for each candidate you will select.

## Map candidates to tiers

Edit [`config/model-catalog.yaml`](../../config/model-catalog.yaml):

| Field | Purpose |
|-------|---------|
| `candidates.<id>.workflow` | API-format workflow path |
| `candidates.<id>.report_tier` | Tier label on `model_comparison` events (e.g. `preview`) |
| `candidates.<id>.min_profiles` | Which host profiles may run this candidate |

Placeholders (`ltx23`, `hunyuan`) stay until you export workflows into `workflows/ltx23/` and `workflows/hunyuan/`.

## Prompt sets

Edit [`config/comparison-prompts.yaml`](../../config/comparison-prompts.yaml). Each prompt lists one or more **seeds**. One sub-run is executed per `(candidate, prompt, seed)`.

Default set `smoke_one` is a single prompt for quick wiring checks.

## Run on 4090 or Spark

1. SSH or sit at the GPU machine; set `FILM_STACK_PROFILE` in `.env` to `4090` or `spark`.
2. Export/update Wan workflow → `workflows/wan22/ti2v_5b_smoke.json` (or candidate-specific path).
3. Start Events API and Workbench on that host (or tunnel ComfyUI to your laptop and keep profile aligned with where Comfy runs).
4. Open **Compare** → select profile → check candidates (e.g. `wan22` only) → choose prompt set → **Run comparison**.
5. Open **Usage** and confirm `model_comparison` rows with wall/GPU seconds and candidate id.
6. Score clips on **Results** → rubric form; use **prompt id** as scene id when entering scores so the Compare results table shows mean rubric.

## Troubleshooting

| Symptom | Check |
|---------|--------|
| HTTP 502 on run | `GET /api/health` → `comfyui: false`; fix URL/tunnel |
| Missing workflow 400/ failed run row | File path in catalog; export from ComfyUI |
| Empty rubric column | Enter rubric with scene id matching comparison `prompt_id` |

## API (optional)

```bash
curl -s -X POST http://127.0.0.1:8787/api/comparison/run \
  -H 'Content-Type: application/json' \
  -d '{"profile":"4090","candidate_ids":["wan22"],"prompt_set_id":"smoke_one"}'
```

Async: add `"async_job": true` and poll `GET /api/jobs/{job_id}`.
