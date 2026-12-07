# Wan 2.2 I2V 14B reference burst — workflow export + operator guide

Operator guide for **Burst mode**: Workbench loops your prompt queue in parallel against Wan 2.2 **I2V** 14B, conditioned on a **reference still**, and keeps generating takes until you press **Stop**. Every prompt gets its own clip folder so the team can sort takes prompt by prompt and cut a master from the best ones.

**Related:** [wan22-chain-workflow-workbook.md](./wan22-chain-workflow-workbook.md), [spark-parallel-deploy.md](./spark-parallel-deploy.md), [dgx-spark-phase1.md](./dgx-spark-phase1.md), [`config/profiles/spark.yaml`](../../config/profiles/spark.yaml), [`config/spark-generation-spec.yaml`](../../config/spark-generation-spec.yaml).

---

## What Burst mode does

| Piece | Behavior |
|-------|----------|
| **Input** | A prompt queue (one prompt per line) plus one reference still, with optional per-prompt reference overrides |
| **Workflow** | `workflows/wan22/i2v_14b_reference.json` (candidate `wan22_14b_i2v`) — you export this, see Part 1 |
| **Parallelism** | `comparison_parallelism` clips in flight at once across the Wan instances in `comfy_instances` (3 on Spark) |
| **Take order** | Round-robin: every prompt gets take N before any prompt gets take N+1, so a stop leaves the prompts even |
| **Seeds** | `base_seed + clip ordinal` — no two takes repeat |
| **Clip location** | `<comfy output>/video/<run>/pNN_<slug>/<run>_pNN_iNNNN_sSEED.mp4` |
| **Run index** | `data/film-projects/bursts/<run>/manifest.json`, `prompts.json`, `prompts/pNN_<slug>/clips.jsonl` |
| **Stop** | Operator-driven. `drain` lets in-flight clips finish; `interrupt` abandons them |
| **Failure policy** | Failed clips are logged and the loop continues; the run aborts itself after **6** consecutive failures |

Burst mode is **not** chain mode: takes are independent, there is no tail conditioning between them and no `master.mp4`. Use the **Merge** tab once you have picked the keepers.

---

## Part 0 — Prerequisites on Spark

```bash
# Three Wan workers (burst fills the pool; see spark-parallel-deploy.md)
for port in 8188 8191 8192; do curl -s "http://127.0.0.1:${port}/system_stats" >/dev/null && echo "${port} ok"; done

cd ~/IT-Capstone
source .venv/bin/activate
pip install -r requirements.txt   # python-multipart, for reference-image upload
```

In `~/IT-Capstone/.env`:

```bash
FILM_STACK_PROFILE=spark
COMFYUI_URL=http://127.0.0.1:8188
COMFY_OUTPUT_DIR=/opt/ai/ComfyUI/output   # adjust to YOUR Comfy output folder
COMFY_INPUT_DIR=/opt/ai/ComfyUI/input     # optional; defaults to the sibling input/ of the output dir
```

`COMFY_INPUT_DIR` matters because `LoadImage` resolves names inside Comfy's **input** folder. Workbench copies your reference still to `<input>/film-refs/<hash>_<name>` and injects that name — content-hashed, so re-runs with the same still copy nothing.

**Weights:** Wan 2.2 **I2V** high/low noise 14B (not T2V), UMT5 text encoder, Wan 2.1 VAE — the same files Part 2 of the [chain workbook](./wan22-chain-workflow-workbook.md) uses.

---

## Part 1 — Export `i2v_14b_reference.json`

### Step 1 — Open the official template

1. Browser → ComfyUI on Spark (`http://127.0.0.1:8188` or tunnel).
2. **Workflow** → browse templates → **Wan 2.2 14B Image-to-Video** ([official doc](https://docs.comfy.org/tutorials/video/wan/wan2_2)).
3. Confirm the diffusion loaders point at your **I2V** high/low noise files, UMT5, Wan 2.1 VAE.

### Step 2 — Three required node contracts

| Node | Requirement | Why |
|------|-------------|-----|
| **LoadImage** (template's start image) | **Title must contain `Reference Image`** | Workbench fills `inputs.image` with the staged reference name each clip |
| **CLIP Text Encode** (positive) | Title must contain **`Positive`** | Workbench injects the prompt line there |
| **SaveVideo** or **VHS_VideoCombine** | Must exist | Workbench overrides `filename_prefix` per clip to build the per-prompt folders |

Rename the `LoadImage` title in the node's title field (double-click the header). Leave the image widget as-is in the saved export; Workbench replaces it at runtime.

If your graph has **more than one** `LoadImage`, Workbench fills titled reference loaders first (alphabetically by title), then any remaining ones — so a later reference-sheet graph with `Reference Image 1`, `Reference Image 2`, … works without code changes.

### Step 3 — Generation settings

Freeze the values from [`config/spark-generation-spec.yaml`](../../config/spark-generation-spec.yaml) unless you deliberately trade quality for throughput (see Part 3):

| Setting | Value |
|---------|-------|
| Width × height | **1280 × 720** |
| Frames | **121** (~5 s @ 24 fps) |
| FPS | **24** |
| Steps | **40** |
| CFG | **6.5** |

### Step 4 — Manual proof before export

1. Point **Reference Image** at your real reference still.
2. Enter one of your 15 prompts in the positive node.
3. **Queue Prompt**; confirm an MP4 under `COMFY_OUTPUT_DIR/video/…`, no OOM, and that the clip clearly starts from the reference.
4. Note the wall time — that number drives your throughput math in Part 3.

### Step 5 — Export and validate

1. **Save (API Format)** → `~/IT-Capstone/workflows/wan22/i2v_14b_reference.json` (replaces the committed placeholder).
2. Validate:

```bash
cd ~/IT-Capstone
python scripts/lint-workflow-export.py     # checks Positive title, Reference Image loader, SaveVideo
pytest tests/test_burst_run.py -q
```

The catalog entry already exists — candidate **`wan22_14b_i2v`** in [`config/model-catalog.yaml`](../../config/model-catalog.yaml) points at this path, and [`config/profiles/spark.yaml`](../../config/profiles/spark.yaml) sets it as `burst_defaults.candidate_id`. Restart Workbench after replacing the file.

---

## Part 2 — Reference still prep

In I2V the reference photo **becomes frame 0**, so treat it as the first frame of every take, not as a mood board.

| Guideline | Detail |
|-----------|--------|
| **Resolution** | Match the graph: **1280 × 720**. Off-aspect stills get letterboxed or stretched by the graph |
| **Content** | The anchor your prompts share — the character in costume, the set, the lighting state |
| **Framing** | Shoot it at the widest framing your prompts need; Wan can push in from a wide, but cannot invent what a tight shot crops out |
| **Cleanliness** | No text overlays, watermarks, or heavy grain — Wan propagates all of it through the take |
| **Format** | PNG or JPG (`.png`, `.jpg`, `.jpeg`, `.webp` accepted by the upload endpoint) |

Produce it **once** and reuse it across all 15 prompts: that shared frame 0 is what makes the takes cuttable together. Use **per-prompt overrides** only for prompts that genuinely need a different location or costume, since each override breaks visual continuity with the rest of the run by design.

---

## Part 3 — Throughput levers (measure before a long unattended run)

Generate **one** clip per setting and record the wall time, then pick a row and freeze it for the whole run. Clips produced with different settings are not fairly comparable when your team sorts takes.

| Lever | Production value | Volume value | Effect |
|-------|-----------------|--------------|--------|
| **Steps** | 40 | 24 | Biggest lever — roughly linear, about a 40% cut in time per clip |
| **Frames** | 121 (~5 s) | 81 (~3.4 s) | Roughly linear; shorter takes also mean more takes to review |
| **Resolution** | 1280 × 720 | 960 × 544 | Large saving; check the result still reads on a projector before committing |
| **Parallelism** | 3 (`comparison_parallelism`) | 3 | Already maxed on Spark: 3 × ~35 GB fits under (128 − 20) × 1.0 = 108 GB |
| **Model** | `wan22_14b_i2v` | `wan22` (TI2V 5B) | Emergency volume mode — many more clips per hour at clearly lower fidelity |

Rough math: at **N** minutes per clip with 3 workers you get about `180 / N` clips per hour. Burst mode reports a live `clips_per_hour` in the Burst tab and in the run manifest — check it after the first few clips and decide whether to restart with cheaper settings before leaving it running.

**Record what you chose** here when you freeze it, so the team knows what the clips were made with:

| Field | Value used for the master sort |
|-------|-------------------------------|
| Steps | |
| Frames / fps | |
| Resolution | |
| Reference still | |
| Run slug | |

---

## Part 4 — Running a burst

### Workbench UI

1. **Burst** tab (top nav, after Chain) → **Host profile: spark**.
2. **Candidate:** `wan22_14b_i2v`.
3. Paste your prompt queue, **one prompt per line**.
4. Set the **reference image** — type a path on the Spark, or upload a still.
5. Optional: **max iterations** / **max clips** as a safety cap; leave blank to run until you stop it.
6. Optional: **run name** (becomes part of the folder name), **stop behavior**.
7. **Start burst**. The per-prompt table and recent-clip table refresh every 5 s.
8. **Stop** when you have enough takes. With `drain` the in-flight clips still finish, so the run closes out a few minutes later.

The browser tab does **not** need to stay open — the run lives in the Workbench process. Reopen the tab and press **Refresh runs** to see progress, or poll the API below.

### API

```bash
curl -s -X POST http://127.0.0.1:8787/api/film/burst-run \
  -H "Content-Type: application/json" \
  -d '{
    "profile": "spark",
    "candidate_id": "wan22_14b_i2v",
    "prompts": ["Rooftop chase, wide.", "Close on the courier.", "Neon alley, slow push."],
    "reference_image": "/home/USER/refs/anchor_720p.png",
    "base_seed": 101,
    "stop_mode": "drain"
  }'
# -> {"job_id": "...", "run_slug": "burst_20261207T151200Z", ...}

# progress
curl -s http://127.0.0.1:8787/api/film/burst-runs/burst_20261207T151200Z | python3 -m json.tool

# stop
curl -s -X POST http://127.0.0.1:8787/api/jobs/<job_id>/stop
```

---

## Part 5 — Sorting the output with your team

```text
/opt/ai/ComfyUI/output/video/<run>/
  p01_rooftop-chase-wide/      p01 take 1, take 2, …
  p02_close-on-the-courier/
  p03_neon-alley-slow-push/
```

- `data/film-projects/bursts/<run>/prompts.json` maps `pNN` folders to full prompt text.
- `data/film-projects/bursts/<run>/prompts/pNN_<slug>/clips.jsonl` has one row per take: seed, wall time, Comfy prompt id, output path, and the Comfy error when a take failed.
- Clips also emit `model_comparison` events (prompt set `burst_run`, with `burst_run_id`, `prompt_index`, `iteration`), so the Usage tab and Phase 1 CSV export include burst takes.
- Run [`scripts/watch-clips-to-onedrive.sh`](../../scripts/watch-clips-to-onedrive.sh) in a tmux session to mirror the per-prompt folders into OneDrive as clips land.
- Pick keepers, then build the cut on the **Merge** tab (`/api/film/merge`) with the paths in splice order.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Status line warns `workflow has no reference image loader` | Export has no `LoadImage` | Re-export with the `Reference Image` title (Part 1 Step 2) |
| Every take ignores the reference | Reference loader is not wired to `WanImageToVideo` start image | Fix the wiring in Comfy, re-export |
| `Reference image not found` | Path is not readable on the Workbench host | Use an absolute path on the Spark, or upload the still through the UI |
| Comfy errors `invalid image file` | Comfy cannot see the staged copy | Set `COMFY_INPUT_DIR` to the input folder of the Comfy that is serving the pool |
| Run aborts with `stop_reason: consecutive_failures` | 6 takes failed in a row — usually OOM or a dead worker | Read the last `clips.jsonl` rows, check Comfy logs, lower resolution/frames or drop to 2 workers |
| Clips all land in one folder in OneDrive | Old flat watcher script | Pull the updated `watch-clips-to-onedrive.sh` (mirrors subfolders) |
| Only one clip runs at a time | Pool has a single Wan instance | Start Comfy on 8191/8192 and confirm `comfy_instances` in `spark.yaml` lists `wan22_14b_i2v` |
| Stop seems to do nothing | `drain` mode waits for in-flight clips | Expect up to one clip's wall time; use `interrupt` for an immediate halt |

---

## Summary diagram

```mermaid
flowchart TB
  subgraph input [Operator input]
    PQ["Prompt queue, 15 lines"]
    REF["Reference still 1280x720"]
  end
  subgraph loop [Burst loop]
    SCHED["Streaming dispatcher, 3 in flight"]
    STOP["Stop: drain or interrupt"]
  end
  subgraph pool [Wan I2V 14B pool]
    C1["Comfy 8188"]
    C2["Comfy 8191"]
    C3["Comfy 8192"]
  end
  OUT["output/video/RUN/pNN_slug/*.mp4"]
  IDX["bursts/RUN: manifest.json + clips.jsonl"]
  PQ --> SCHED
  REF --> SCHED
  SCHED --> C1 --> OUT
  SCHED --> C2 --> OUT
  SCHED --> C3 --> OUT
  SCHED --> IDX
  STOP --> SCHED
```
