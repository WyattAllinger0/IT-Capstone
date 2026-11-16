# Spark parallel Compare and segment runs — deploy and operator guide

Deploy Workbench parallel scheduling, three ComfyUI instances (Compare layout), optional Wan worker pool (segment concurrent layout), and long-form **chain** / **concurrent** segment batches on DGX Spark.

**Related:** [dgx-spark-phase1.md](./dgx-spark-phase1.md), [`config/profiles/spark.yaml`](../../config/profiles/spark.yaml), [`.env.example`](../../.env.example).

---

## 1. Pull code on Spark

```bash
cd ~/IT-Capstone
git pull
source .venv/bin/activate   # or your venv path
pip install -e ".[dev]"       # if dependencies changed
```

---

## 2. Environment (Workbench + Events)

Edit `~/IT-Capstone/.env`:

```bash
FILM_STACK_PROFILE=spark
COMFYUI_URL=http://127.0.0.1:8188
COMFY_OUTPUT_DIR=/opt/ai/ComfyUI/output
EVENTS_STORE_URL=http://127.0.0.1:8788
EVENTS_API_KEY=<same-long-key-on-events-and-workbench>

# Optional overrides (defaults live in config/profiles/spark.yaml)
FILM_COMPARISON_PARALLELISM=3
FILM_MEMORY_BUDGET_GB=128
FILM_MEMORY_SLUSH_GB=20
FILM_MAX_POOL_UTIL=1.0
FILM_CHAIN_TAIL_FRAME_COUNT=24
```

Restart Workbench and Events after `.env` changes:

```bash
# Example: tmux sessions or systemd — adjust to your layout
pkill -f "uvicorn workbench.app" || true
pkill -f "uvicorn film_pipeline.events_server" || true

cd ~/IT-Capstone
source .venv/bin/activate
uvicorn film_pipeline.events_server:app --host 0.0.0.0 --port 8788 &
uvicorn workbench.app:app --host 0.0.0.0 --port 8787 &
```

---

## 3. ComfyUI pool — Compare layout (recommended for Phase 1 midterm)

One Comfy process per production candidate. Shared model root (e.g. `/opt/ai/film-models`).

### 3a. Start three instances (tmux example)

**Session `comfy-wan`** — port 8188:

```bash
cd /opt/ai/ComfyUI   # your Comfy install
source venv/bin/activate
python main.py --listen 127.0.0.1 --port 8188
```

**Session `comfy-hunyuan`** — port 8189:

```bash
cd /opt/ai/ComfyUI
source venv/bin/activate
python main.py --listen 127.0.0.1 --port 8189
```

**Session `comfy-ltx`** — port 8190:

```bash
cd /opt/ai/ComfyUI
source venv/bin/activate
python main.py --listen 127.0.0.1 --port 8190
```

URLs must match [`config/profiles/spark.yaml`](../../config/profiles/spark.yaml) `comfy_instances`.

### 3b. Verify pool health

```bash
curl -s "http://127.0.0.1:8787/api/comfy/pool-health?profile=spark" | python3 -m json.tool
curl -s http://127.0.0.1:8188/system_stats | head
curl -s http://127.0.0.1:8189/system_stats | head
curl -s http://127.0.0.1:8190/system_stats | head
```

Each instance should show `"reachable": true`.

---

## 4. Optional — Wan worker pool (3× concurrent segments)

**Do not** run full Compare (3 models) and 3× Wan at maximum load unless admission keeps total concurrent heavy jobs ≤ 3.

Uncomment the extra `wan22_14b` rows in `config/profiles/spark.yaml` (ports **8191**, **8192**), then start two more Comfy processes:

```bash
python main.py --listen 127.0.0.1 --port 8191
python main.py --listen 127.0.0.1 --port 8192
```

Restart Workbench after editing `spark.yaml`.

---

## 5. Workflow exports (operator)

**Wan 2.2 T2V + chain I2V (24-frame tail):** follow the step-by-step workbook  
→ **[wan22-chain-workflow-workbook.md](./wan22-chain-workflow-workbook.md)** (Comfy clicks, node titles, frame counts, validation).

Short file list:

| Candidate | Path |
|-----------|------|
| Wan 14B T2V | `workflows/wan22/t2v_14b_production.json` |
| Wan 14B I2V chain (last frame) | `workflows/wan22/i2v_14b_chain.json` (you create; workbook Part 2) |
| Wan 14B I2V chain (FMLF) | `workflows/wan22/i2v_14b_fmlf_chain.json` — **replace placeholder** with Spark export (workbook **Part 2c**) |
| Hunyuan | `workflows/hunyuan/t2v_smoke.json` |
| LTX | `workflows/ltx23/t2v_smoke.json` |

Update [`config/profiles/spark.yaml`](../../config/profiles/spark.yaml) `segment_defaults.chain_i2v_workflow` after the I2V export exists.

Optional hardening: add **VWaitForVRAM** upstream of heavy loaders (`min_free_gb: 20`). Re-export after Comfy template changes.

```bash
cd ~/IT-Capstone
python scripts/lint-workflow-export.py
```

---

## 6. Run your first 3 prompts (parallel Compare)

Goal: **3 prompts × 1 iteration × 3 candidates** = 9 jobs, up to **3 at a time** (one per Comfy instance).

### 6a. UI (Mac tunnel to Spark)

```bash
ssh -L 8787:127.0.0.1:8787 -L 8188:127.0.0.1:8188 user@spark-host
```

Open `http://127.0.0.1:8787` → **Compare** → profile **spark** → check **ltx23**, **hunyuan**, **wan22_14b**.

**Prompt queue** — enter **3 lines** (one prompt per line), iterations **1**, then **Run prompt queue**. Leave the tab open until the job completes.

### 6b. API (same batch)

```bash
curl -s -X POST http://127.0.0.1:8787/api/comparison/queue-run \
  -H "Content-Type: application/json" \
  -d '{
    "profile": "spark",
    "candidate_ids": ["ltx23", "hunyuan", "wan22_14b"],
    "prompts": [
      "Prompt one: wide establishing shot at dusk.",
      "Prompt two: medium shot, character walks toward camera.",
      "Prompt three: close detail of hands on a prop."
    ],
    "iterations": 1,
    "base_seed": 101,
    "async_job": true
  }'
```

Poll job status (replace `JOB_ID`):

```bash
curl -s "http://127.0.0.1:8787/api/jobs/JOB_ID" | python3 -m json.tool
```

Refresh results / export CSV from the Compare tab or:

```bash
curl -s "http://127.0.0.1:8787/api/comparison/export.csv" -o phase1-comparison.csv
```

---

## 7. Queue another 3 (or more) prompts

Add lines to the prompt queue textarea (or API `prompts` array). Example **6 prompts** × 3 candidates = **18** jobs; Workbench still caps **3 concurrent** Comfy runs via `FILM_COMPARISON_PARALLELISM` and memory admission.

```bash
curl -s -X POST http://127.0.0.1:8787/api/comparison/queue-run \
  -H "Content-Type: application/json" \
  -d '{
    "profile": "spark",
    "candidate_ids": ["ltx23", "hunyuan", "wan22_14b"],
    "prompts": [
      "Prompt four: interior, soft window light.",
      "Prompt five: exterior alley, rain reflections.",
      "Prompt six: two-shot dialogue, static camera."
    ],
    "iterations": 1,
    "base_seed": 201,
    "async_job": true
  }'
```

Failed rows are independent — re-run a subset by posting only the failed prompt lines (or use UI queue with those lines only).

---

## 8. Long-form segments (3 segments smoke)

### Concurrent (3 Wan workers if pool configured)

**Chain** tab (top nav, after Compare) → host profile **spark** → mode **Concurrent** → candidate **wan22_14b** → base prompt → segment **4** s, target **12** s (3 segments). Optional: three lines in **per-segment prompts**.

```bash
curl -s -X POST http://127.0.0.1:8787/api/film/segment-run \
  -H "Content-Type: application/json" \
  -d '{
    "profile": "spark",
    "candidate_id": "wan22_14b",
    "execution_mode": "concurrent",
    "base_prompt": "Cinematic tracking shot through a neon market.",
    "segment_duration_s": 4,
    "target_duration_s": 12,
    "segment_prompts": [
      "Segment 0: enter the market.",
      "Segment 1: pass food stalls.",
      "Segment 2: exit to quiet street."
    ],
    "seed": 101,
    "stitch": true,
    "async_job": true
  }'
```

Manifest: `data/film-projects/<project_id>/manifest.json` (per segment: `ok`, `comfy_status`, `comfy_error`; top level: `stitched`, `stitch_error`)  
Per-segment Comfy history: `data/film-projects/<project_id>/segments/NNN/comfy_history.json`  
Master (only if every segment succeeded and stitch runs): `data/film-projects/<project_id>/master.mp4`

### Chain (T2V → I2V with 24-frame tail)

Set mode **Chain**, same durations. Segment 1+ uses the I2V workflow from `spark.yaml` (`chain_i2v_workflow`): **`tail_24f.mp4`** injected into the titled loader (**`Tail ReferenceVideo`**). Manifest **`chain_conditioning`**: `fmlf_24f_video` (FMLF file), `tail_24f` (standard chain), or `single_frame_fallback` if tail extract fails. Details: [wan22-chain-workflow-workbook.md](./wan22-chain-workflow-workbook.md) Part 2 vs Part 2c.

### Resume / fix one segment (same project)

Chain tab → select project → **Start shot** = **Through shot** = bad shot number (e.g. 11). Requires shot 10 ok on disk for tail extract. Preserves later shots unless you extend **Through shot**.

If you send `segment_prompts`, it must contain one string per segment (20 strings for 80 s / 4 s), not one placeholder. That list replaces the prompts stored on the manifest. If you omit `segment_prompts`, every segment is generated from `base_prompt`. Do not copy a one-element `"..."` example and expect it to run.

```bash
curl -s -X POST http://127.0.0.1:8787/api/film/segment-run \
  -H "Content-Type: application/json" \
  -d '{
    "profile": "spark",
    "candidate_id": "wan22_14b",
    "execution_mode": "chain",
    "base_prompt": "Placeholder — prompts come from base_prompt when segment_prompts is omitted.",
    "segment_duration_s": 4,
    "target_duration_s": 80,
    "project_id": "YOUR_PROJECT_ID",
    "start_segment_index": 10,
    "end_segment_index": 10,
    "preserve_after_end": true,
    "async_job": false
  }'
```

`segment_prompts` is omitted on purpose. A one-element list does not match a 20-segment run.

- `GET /api/film/segment-projects` returns `{ "projects": [ ... ] }`.
- `GET /api/film/segment-projects/{id}` returns the manifest and a summary (`ok_count`, `segment_count`, `next_suggested_start`, per-shot `ok` / `output_path` / `comfy_status` / `error`). Unknown id is 404. An id containing `..` is 400.
- `POST /api/film/merge` body is `{ "clips": ["path", "path"], "output_name": "cut.mp4" }`. Missing ffmpeg is 503.

### Merge clips (no Comfy)

**Merge** tab or `POST /api/film/merge` with `clips: ["path1", "path2", ...]` — ffmpeg concat to `data/film-projects/merges/`.

---

## 9. Troubleshooting

| Symptom | Action |
|---------|--------|
| Only 1 job at a time | Check `FILM_COMPARISON_PARALLELISM`; profile must be `spark`; three Comfy URLs reachable |
| Admission wait / slow start | Lower parallelism to 2; increase slush; ensure no extra GPU jobs |
| OOM / hang | Stop fourth Comfy instance; use OOM fallback resolution in [dgx-spark-phase1.md](./dgx-spark-phase1.md) |
| Wrong Comfy URL in events | Fix `comfy_instances` in `spark.yaml`; restart Workbench |
| Chain fails on tail | Prior segment MP4 must exist on disk where Workbench/ffmpeg runs; need ≥24 frames at 24 fps |
| Stitch failed | Read top-level `stitch_error` in the manifest. Usually a segment failed (no master by design) or a segment file is missing on disk |
| Segment `ok: false`, `comfy_status: error` | Read `comfy_error` (node id, exception) in the manifest, then `segments/NNN/comfy_history.json` for the traceback |
| Segment `ok: false`, `comfy_status: rejected` | Comfy refused the prompt before running. `comfy_error.body` names the bad input (for example a missing model or an invalid value) |
| Segment `ok: true` but no MP4 | Should not happen now: this is recorded as `ok: false` with `reason: no_output_on_disk` |

---

## 10. Verify gates (dev)

```bash
cd ~/IT-Capstone
pytest tests/ -q
python -m compileall src/film_pipeline workbench
./scripts/sync-events.sh
```
