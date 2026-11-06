# Wan 2.2 14B workflow workbook — T2V + chain-friendly I2V (24-frame tail)

Operator workbook for DGX Spark: build **two** ComfyUI API exports Workbench uses for long-form **chain** segments, plus the same T2V export for **Compare** and **concurrent** segments.

**Related:** [Comfy Wan 2.2 official tutorial](https://docs.comfy.org/tutorials/video/wan/wan2_2), [dgx-spark-phase1.md](./dgx-spark-phase1.md), [spark-parallel-deploy.md](./spark-parallel-deploy.md), [plan-wan22-fmlf-chain.md](./plan-wan22-fmlf-chain.md), [`config/spark-generation-spec.yaml`](../../config/spark-generation-spec.yaml), [`config/profiles/spark.yaml`](../../config/profiles/spark.yaml).

---

## What Workbench expects (read this first)

| Run | Workflow file | When |
|-----|----------------|------|
| **T2V** | `workflows/wan22/t2v_14b_production.json` | Compare, segment **0**, concurrent **every** segment |
| **I2V (chain)** | `workflows/wan22/i2v_14b_chain.json` (you create) | Segment **1, 2, …** in **chain** mode — **last-frame** Path A/B |
| **I2V (chain, FMLF)** | `workflows/wan22/i2v_14b_fmlf_chain.json` | Segment **1, 2, …** in **chain** mode — **multi-frame refs** from `tail_24f.mp4` (see **Part 2c**) |

**Chain tail (segment k → k+1):**

1. Workbench saves segment k’s MP4 under Comfy’s output tree (`COMFY_OUTPUT_DIR`).
2. ffmpeg cuts the last **24 frames** (~**1 s @ 24 fps**) → `tail_24f.mp4` (`FILM_CHAIN_TAIL_FRAME_COUNT`, default 24).
3. Workbench injects that path into your I2V graph on the **first** node that matches:
   - **Title** contains: `tail`, `referencevideo`, `reference video`, `start image`, `input video`, or
   - **class_type** is one of: `LoadImage`, `LoadVideo`, `VHS_LoadVideo`, `VHS_LoadVideoPath`, `ImageLoad`.

**Important:** The official **Wan 2.2 14B I2V** template uses a single **LoadImage** (one still). It does **not** consume a 24-frame MP4 directly. For chain-friendly behavior you should either:

- **Recommended (Path A):** Add a **Load Video** node titled **`Tail ReferenceVideo`**, then convert video → **last frame image** inside the graph before `WanImageToVideo`, **or**
- **Simple (Path B):** Use **LoadImage** titled **`Tail ReferenceImage`** and accept **single-frame** conditioning (Workbench falls back to `tail_last.png` if 24-frame extract fails — for reliable Path B, see §6.3).

**Do not** point a plain `LoadImage` at an `.mp4` path; Comfy expects an image file there.

**24 separate photos?** Stock 14B I2V: **no**. Workbench chain: **one** file (`tail_24f.mp4` or `tail_last.png`). Multi-image Wan 2.2 graphs exist in Comfy (see **Part 2b**).

---

## Targets (numbers to freeze in both graphs)

### Midterm / Compare (full clip)

From [`config/spark-generation-spec.yaml`](../../config/spark-generation-spec.yaml):

| Setting | Value |
|---------|--------|
| Width × height | **1280 × 720** |
| Frames | **121** (~5 s @ 24 fps) |
| FPS | **24** |
| Steps | **40** |
| CFG | **6.5** |

### Long-form segments (4 s each)

When you tune graphs for **segment** runs (`segment_duration_s: 4`):

| Setting | Value |
|---------|--------|
| Width × height | **1280 × 720** (match production) |
| Frames | **96** (4 s × 24 fps) |
| FPS | **24** |
| Steps / CFG | Same as production unless OOM |

Use **96 frames** in `EmptyHunyuanLatentVideo` (or equivalent) on **segment** exports. Keep **121** on the midterm T2V export if Compare uses that file.

---

## Part 0 — Prerequisites on Spark

```bash
# Comfy running (Wan worker — port 8188 in default layout)
curl -s http://127.0.0.1:8188/system_stats | head

# Repo + env
cd ~/IT-Capstone
source .venv/bin/activate
```

In `~/IT-Capstone/.env`:

```bash
FILM_STACK_PROFILE=spark
COMFYUI_URL=http://127.0.0.1:8188
COMFY_OUTPUT_DIR=/opt/ai/ComfyUI/output   # adjust to YOUR Comfy output folder
```

**Models:** T2V and I2V use **different** diffusion weight pairs on Wan 2.2 14B. Download via [Comfy-Org/Wan_2.2_ComfyUI_Repackaged](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged) (see [dgx-spark-phase1.md § Wan 14B](./dgx-spark-phase1.md)).

| Role | Example files (under `/opt/ai/film-models/`) |
|------|-----------------------------------------------|
| T2V high / low noise | `wan2.2_t2v_high_noise_14B_fp8_scaled.safetensors`, `wan2.2_t2v_low_noise_14B_fp8_scaled.safetensors` |
| I2V high / low noise | `wan2.2_i2v_high_noise_14B_fp16.safetensors` (or fp8 repack name), `wan2.2_i2v_low_noise_14B_fp16.safetensors` |
| Text encoder | `umt5_xxl_fp8_e4m3fn_scaled.safetensors` |
| VAE | `wan_2.1_vae.safetensors` |

Install **Video Helper Suite** (VHS) if you follow Path A (`VHS_LoadVideo` / video tools). Restart Comfy after custom nodes.

---

## Part 1 — T2V workflow (`t2v_14b_production.json`)

### Step 1 — Open template

1. Browser → ComfyUI on Spark (`http://127.0.0.1:8188` or tunnel).
2. **Workflow** → browse templates → **Wan 2.2 14B Text-to-Video** (wording may be “T2V” / “Text to Video”).
3. Confirm loaders point at your **T2V** high/low noise files, UMT5, Wan 2.1 VAE.

### Step 2 — Prompt nodes (required for Workbench)

1. Find **CLIP Text Encode (Positive Prompt)** (or similar).
2. In node **Title** field, ensure the word **`Positive`** appears (e.g. keep default title).
3. Negative prompt node: any title (Workbench does not inject negative).

### Step 3 — Generation settings

1. Set resolution **1280 × 720**.
2. Set frame count **121** for Compare / **96** if this file is **only** for 4 s segments (or maintain two exports).
3. Set steps **40**, CFG **6.5** (or your frozen production values).
4. **SaveVideo** (or VHS Video Combine) must exist; set filename prefix pattern if you like (Workbench overrides prefix per job).

### Step 4 — Manual proof

1. Enter a short positive prompt.
2. **Queue Prompt** → wait for MP4 under `COMFY_OUTPUT_DIR/video/…`.
3. Note wall time and memory; confirm no OOM.

### Step 5 — Export API JSON

1. **Save (API Format)** → `~/IT-Capstone/workflows/wan22/t2v_14b_production.json`
2. Commit when stable:

```bash
cd ~/IT-Capstone
git add workflows/wan22/t2v_14b_production.json
```

### Step 6 — Register in catalog

Candidate `wan22_14b` in [`config/model-catalog.yaml`](../../config/model-catalog.yaml) should already point at `workflows/wan22/t2v_14b_production.json`. Update only if you used a different path.

---

## Part 2 — Chain-friendly I2V workflow (`i2v_14b_chain.json`)

### Step 1 — Open I2V template

1. ComfyUI → template **Wan 2.2 14B Image-to-Video** ([official doc](https://docs.comfy.org/tutorials/video/wan/wan2_2)).
2. Switch diffusion loaders to **I2V** high/low noise weights (not T2V).
3. Confirm **WanImageToVideo** (or equivalent) is present.

### Step 2 — Path A (recommended): 24-frame tail video → last frame → I2V

Goal: Workbench drops `tail_24f.mp4`; the graph turns that into the **start image** Wan I2V expects.

1. **Add** a video loader node (pick one):
   - **VHS Load Video** (`VHS_LoadVideo` / `VHS_LoadVideoPath`), or
   - Native **LoadVideo** if your Comfy build includes it.
2. Set the node **Title** to exactly: **`Tail ReferenceVideo`**
   - Workbench searches titles containing `tail` / `referencevideo` (case insensitive).
3. Leave the video path **empty** in the saved template (Workbench fills an absolute path at runtime).
4. **Add** nodes to derive **one frame** for I2V, for example:
   - VHS: load video → **Select Images** / **Get Image Count** workflow that picks the **last** frame, or
   - Any “last frame of video” utility your node pack provides.
5. **Connect** that image to the **start image** input on **WanImageToVideo** (disconnect the old manual **LoadImage** from the template, or leave manual LoadImage for lab tests only — chain jobs must use the tail branch).
6. Optional: add a **Preview Image** after last-frame extract for debugging.

**Manual test (before export):**

1. Run segment 0 in Comfy or use any 96-frame 720p MP4.
2. Create a 1 s tail clip:

```bash
ffmpeg -sseof -1 -i /path/to/segment0.mp4 -frames:v 24 -c:v libx264 -pix_fmt yuv420p /tmp/tail_24f.mp4
```

3. In Comfy, set **Tail ReferenceVideo** to `/tmp/tail_24f.mp4`, queue once, confirm motion continues reasonably from the tail.

### Step 3 — Path B (simpler): single-frame tail

1. Rename / duplicate **LoadImage** used for start frame → title **`Tail ReferenceImage`**.
2. For manual tests, load a **PNG/JPG** (last frame exported from ffmpeg).
3. Workbench: if full 24-frame extract fails, it uses **`tail_last.png`** (single-frame fallback). For consistent Path B, ensure prior segment MP4 exists and `COMFY_OUTPUT_DIR` is correct so ffmpeg can extract frames.

Path B gives **weaker** motion continuity than Path A but matches the official I2V API (one still).

### Step 4 — Segment length in I2V graph

1. Set latent / frame length to **96** for **4 s** segments @ 24 fps (not 121).
2. Match width/height to T2V (**1280 × 720**).

### Step 5 — Prompt node

1. Positive CLIP node title must include **`Positive`** (same rule as T2V).
2. Workbench injects the **segment prompt text** there each segment.

### Step 6 — SaveVideo

1. Keep **SaveVideo** or **VHS_VideoCombine** so outputs land under `output/video/`.
2. Workbench sets `filename_prefix` to `video/seg_XXX` per segment.

### Step 7 — Export and wire config

1. **Save (API Format)** → `~/IT-Capstone/workflows/wan22/i2v_14b_chain.json`
2. Edit [`config/profiles/spark.yaml`](../../config/profiles/spark.yaml):

```yaml
segment_defaults:
  candidate_id: wan22_14b
  chain_i2v_workflow: workflows/wan22/i2v_14b_chain.json
```

3. Restart Workbench after config change.

---

## Part 2c — FMLF chain (`i2v_14b_fmlf_chain.json`) — 1 s tail → **WanMultiFrameRefToVideo**

Use this when you want **multi-frame reference conditioning** from the prior segment’s last second (not only one still from Path A). Workbench still injects **one** path: `tail_24f.mp4` (absolute). Your Comfy graph must **load that MP4** and turn it into a **batch of IMAGE** (typically **24** frames) feeding **`WanMultiFrameRefToVideo`**.

**Full plan:** [plan-wan22-fmlf-chain.md](./plan-wan22-fmlf-chain.md).

### Prerequisites (Spark / Comfy)

| Step | Action |
|------|--------|
| 1 | Comfy under `/opt/ai/ComfyUI` (or your path) per [dgx-spark-phase1.md](./dgx-spark-phase1.md) |
| 2 | Install [ComfyUI-Wan22FMLF](https://github.com/wallen0322/ComfyUI-Wan22FMLF) → `custom_nodes/ComfyUI-Wan22FMLF`, install `requirements.txt`, restart Comfy |
| 3 | Install **Video Helper Suite** (VHS) if not already — needed for Load Video / frame ops |
| 4 | Weights: Wan 2.2 **I2V** high/low (not T2V), UMT5, Wan 2.1 VAE — same as Part 2 |
| 5 | Workbench and Comfy on the **same machine** (or shared filesystem) so Workbench’s absolute path to `data/film-projects/.../tail_24f.mp4` is readable by Comfy |

### Build the graph (operator, once)

1. Comfy → load template **Wan 2.2 14B Image-to-Video** ([official doc](https://docs.comfy.org/tutorials/video/wan/wan2_2)); ensure **I2V** checkpoints.
2. Add **VHS** video loader; set node **Title** to exactly **`Tail ReferenceVideo`** (Workbench matches this title for inject).
3. Wire **Tail ReferenceVideo** → nodes that output **24** frames as **`IMAGE`** (batch or list your FMLF node accepts). Match **`chain_tail_frame_count`** in [`config/profiles/spark.yaml`](../../config/profiles/spark.yaml) (default **24**).
4. Replace **`WanImageToVideo`** conditioning with **`WanMultiFrameRefToVideo`**:
   - Connect **`ref_images`** from the frame batch.
   - Set **`length`** = **96**, **`width`** × **`height`** = **1280** × **720** for 4 s @ 24 fps segments.
   - Set **`ref_positions`** to **start-anchored** continuity (e.g. comma-separated indices **`0,1,2,...,23`** aligned to the 96-frame latent grid per FMLF docs). **Avoid** leaving positions empty if the goal is “continue from the prior second” rather than spreading keys across the whole clip.
5. Positive CLIP node title must include **`Positive`** (Workbench prompt inject).
6. Keep **SaveVideo** / **VHS_VideoCombine**; filename pattern compatible with Workbench prefix (`video/seg_XXX`).
7. **Save (API Format)** → `~/IT-Capstone/workflows/wan22/i2v_14b_fmlf_chain.json` (overwrite the repo **placeholder**; see below).

**Placeholder in repo:** [`workflows/wan22/i2v_14b_fmlf_chain.json`](../../workflows/wan22/i2v_14b_fmlf_chain.json) is a minimal stub so CI can lint titles/class types. **Replace it** with your real Spark export before production runs.

### Wire config

In [`config/profiles/spark.yaml`](../../config/profiles/spark.yaml):

```yaml
segment_defaults:
  candidate_id: wan22_14b
  chain_i2v_workflow: workflows/wan22/i2v_14b_fmlf_chain.json
```

Restart Workbench. To revert to last-frame chain only, point `chain_i2v_workflow` back to `workflows/wan22/i2v_14b_chain.json`.

### Manifest (Workbench)

For segment 1+, `manifest.json` segment entries include **`chain_conditioning`**: **`fmlf_24f_video`** when the tail MP4 injected and the workflow filename contains **`fmlf`**; **`tail_24f`** for the standard chain file; **`single_frame_fallback`** if ffmpeg could not extract the tail and Workbench used `tail_last.png`.

### Validate

```bash
cd ~/IT-Capstone
python scripts/lint-workflow-export.py
pytest tests/test_segment_workflow.py -q
```

### How to start a generation (Workbench)

Same as [spark-parallel-deploy.md §8](./spark-parallel-deploy.md#8-long-form-segments-3-segments-smoke):

- Compare → **Long-form segments** → **Execution mode: Chain** → candidate **wan22_14b** → segment duration **4** s → target **60** s for ~**15** segments (or **12** s for a 3-seg smoke).
- Optional: one line per segment in **per-segment prompts** (line count must equal segment count).
- **Run segment batch**. Leave the tab open until the job completes.

**API:**

```bash
curl -s -X POST http://127.0.0.1:8787/api/film/segment-run \
  -H "Content-Type: application/json" \
  -d '{
    "profile": "spark",
    "candidate_id": "wan22_14b",
    "execution_mode": "chain",
    "base_prompt": "Continuity test.",
    "segment_duration_s": 4,
    "target_duration_s": 12,
    "segment_prompts": [
      "Segment 0 opening.",
      "Segment 1 continue motion.",
      "Segment 2 resolve."
    ],
    "seed": 101,
    "stitch": true,
    "async_job": true
  }'
```

Outputs: `data/film-projects/<project_id>/manifest.json`, per-segment MP4s, **`master.mp4`** when stitch succeeds.

---

## Part 2b — Can you pass **24 photos** to Wan 2.2 14B I2V?

### Short answer (official template + Workbench chain)

| Question | Answer |
|----------|--------|
| Does **stock** Wan 2.2 **14B I2V** (`WanImageToVideo` + one **LoadImage**) accept 24 stills? | **No.** One **start image** drives generation; the rest is text + latent rollout. |
| Does Workbench **auto-inject 24 PNG paths** into Comfy? | **No.** It injects **one** path: `tail_24f.mp4` (preferred) or **`tail_last.png`** (fallback). |
| Why does the repo talk about **24 frames** then? | ffmpeg keeps the **last ~1 s** of the prior segment as a **short MP4** so *your* graph can derive conditioning (usually **one** frame). The number **24** is a **tail clip length**, not “Wan consumes 24 images.” |

So for **chain mode with `i2v_14b_chain.json` as documented here**, you are **not** passing 24 photos to the model unless you build a **different** Comfy graph (below) and accept that Workbench will **not** wire it automatically today.

### What “24 photos” would mean in practice

If you literally want **24 separate image files** (e.g. `tail_0001.png` … `tail_0024.png`) as **reference conditioning**:

1. **Not supported** by the official [Wan 2.2 I2V tutorial graph](https://docs.comfy.org/tutorials/video/wan/wan2_2).
2. **Possible in Comfy** only if you switch to a **multi-frame reference** workflow (custom nodes or Bernini), then **manually** load or batch those images in the UI—or extend Workbench later to export/inject a folder of frames.

---

### Option 1 — Stay on official I2V (what this workbook + Workbench target)

**Conditioning used:** 1 image (from last frame of tail video, or `tail_last.png`).

**Best continuity for chain without new node packs:** Path A — **`Tail ReferenceVideo`** → last frame → **`WanImageToVideo`**.

You *can* extract 24 PNGs for your own inspection or manual tests:

```bash
mkdir -p /tmp/tail_frames
ffmpeg -sseof -1 -i /path/to/segment0.mp4 -frames:v 24 /tmp/tail_frames/tail_%04d.png
```

Workbench **does not** pass that folder to Comfy. Only **`tail_24f.mp4`** or **`tail_last.png`** under `data/film-projects/.../segments/NNN/`.

---

### Option 2 — Comfy built-in **BerniniConditioning** (Wan2.2-A14B, up to **8** images)

Comfy documents [**BerniniConditioning**](https://docs.comfy.org/built-in-nodes/BerniniConditioning) for Wan2.2-A14B: reference **images** (and optional source/reference **video**) encoded as in-context tokens.

| Limit | Detail |
|-------|--------|
| Reference **images** | **Up to 8**, not 24 |
| Task | Inferred from what you connect (e.g. `reference_images` only → reference-to-video **r2v**) |
| Workbench | **No** injection for Bernini inputs; separate export, manual or future app support |

Use this when you want **a few key stills** (character, prop, style), not a full 24-frame motion tail.

---

### Option 3 — **ComfyUI-Wan22FMLF** (true **N-frame** reference, including 24)

Community pack: [wallen0322/ComfyUI-Wan22FMLF](https://github.com/wallen0322/ComfyUI-Wan22FMLF) — nodes such as **`WanMultiFrameRefToVideo`** for Wan **2.2 A14B I2V**.

| Capability | Notes |
|------------|--------|
| **N reference images** | 2, 3, 4, **24**, etc. via `ref_images` (batch of IMAGE) |
| **Where refs apply in time** | `ref_positions` — e.g. leave empty for auto spread, or `"0,0.5,1.0"` ratios, or absolute indices like `"0,20,40,60,80"` for a 81-frame clip |
| **Segment length** | Match your graph: **96** frames for 4 s @ 24 fps; docs often recommend **4n+1** lengths for some Wan graphs—validate in Comfy before freezing |
| **Dual-path I2V** | High/low noise conditioning outputs; wire like other Wan 2.2 two-stage graphs |
| **Workbench chain** | **Supported** when the graph unpacks **`tail_24f.mp4`** inside Comfy — see **Part 2c** (`i2v_14b_fmlf_chain.json`; one injected path). |

**Manual lab workflow (24 frames from prior segment):**

1. Install **Video Helper Suite** + **ComfyUI-Wan22FMLF**; restart Comfy.
2. Start from Wan 2.2 **I2V** template; replace **`WanImageToVideo`** conditioning path with **`WanMultiFrameRefToVideo`** per the pack README.
3. Add **VHS Load Video** (optional title for your notes only — Workbench will not fill 24 loaders):
   - Either load `tail_24f.mp4` and use **VHS Split / Select** nodes to emit a **batch of 24 IMAGE** into `ref_images`, **or**
   - Use **Load Image** × 24 in the UI for a one-off test (not maintainable for automation).
4. Set **`length`** = **96**, **`width`/`height`** = **1280×720**, **`ref_positions`** = `""` (auto) or explicit list of 24 indices in `0…95` (expect positions to snap to 4-frame boundaries in latent space).
5. Tune **`ref_strength_*`** / motion knobs per pack docs; queue once with a segment prompt.
6. **Save (API Format)** only after you confirm quality; treat as a **second I2V product** beside `i2v_14b_chain.json`.

**Expectation management:** 24 refs **constrain** motion at many time points; they are **not** the same as “continue the exact pixel motion from the last second.” For **story chain** from a prior MP4, Path A (last frame) or a **small** number of refs (first + last of tail) often behaves more predictably than 24 evenly spaced stills.

---

### Option 4 — **Wan2.2 Fun Control** (not 24 photos)

[Wan2.2 Fun Control](https://docs.comfy.org/tutorials/video/wan/wan2-2-fun-control) takes a **control video** (Canny, depth, pose, etc.), not a stack of arbitrary photos. Useful for guided motion, **not** a drop-in replacement for chain tail conditioning.

---

### Decision table

| Goal | Recommendation |
|------|----------------|
| Workbench **chain** with minimal setup | **Part 2 Path A** — one tail MP4 → **one** start frame → official **I2V** |
| Strongest **automated** continuity today in this repo | Same; Workbench only injects **one** media path |
| **24 stills** as temporal refs inside Wan 2.2 14B | **ComfyUI-Wan22FMLF** (`WanMultiFrameRefToVideo`); **manual** graph; no Workbench multi-PNG inject yet |
| Up to **8** style/character stills (not full tail) | **BerniniConditioning** graph |
| “Pass 24 photos” meaning “use the last second of video” | That is **`tail_24f.mp4`**, not 24 PNGs; Wan stock I2V still uses **one** derived frame unless you adopt Option 3 |

---

### Workbench hook (optional PNG batch — not implemented)

If you need **24 separate PNG files** injected without MP4 unpack in Comfy: ffmpeg could write `segments/NNN/tail_frames/tail_%04d.png` and extend `_inject_tail_media` to fill multiple titled loaders — not required for **Part 2c** (MP4 path + in-graph split).

---

## Part 3 — Validate exports (checklist)

Copy this checklist; tick each box on Spark.

### T2V (`t2v_14b_production.json`)

- [ ] Template runs manually in Comfy (MP4 on disk)
- [ ] Positive prompt node title contains **`Positive`**
- [ ] **SaveVideo** (or VHS combine) present
- [ ] 1280×720, 121 frames (Compare) or 96 frames (4 s segments)
- [ ] File committed under `workflows/wan22/`

### I2V chain (`i2v_14b_chain.json`)

- [ ] Uses **I2V** weights (not T2V)
- [ ] Node titled **`Tail ReferenceVideo`** (Path A) and/or **`Tail ReferenceImage`** (Path B)
- [ ] Path A: last frame of tail video reaches **WanImageToVideo** start input
- [ ] Manual test with `/tmp/tail_24f.mp4` succeeds
- [ ] Positive prompt title contains **`Positive`**
- [ ] **SaveVideo** present
- [ ] `spark.yaml` → `chain_i2v_workflow` points at this file
- [ ] `COMFY_OUTPUT_DIR` in `.env` matches Comfy’s output folder

### Quick JSON sanity (optional)

```bash
cd ~/IT-Capstone
python3 - <<'PY'
import json
from pathlib import Path
for p in ["workflows/wan22/t2v_14b_production.json", "workflows/wan22/i2v_14b_chain.json"]:
    path = Path(p)
    if not path.is_file():
        print("MISSING", p)
        continue
    data = json.loads(path.read_text())
    titles = [ (n.get("_meta") or {}).get("title","") for n in data.values() if isinstance(n, dict) ]
    print(p, "nodes", len(data), "| tail/ref titles:", [t for t in titles if "tail" in t.lower() or "reference" in t.lower()])
    print("  positive ok:", any("positive" in t.lower() for t in titles))
PY
```

---

## Part 4 — End-to-end chain smoke (Workbench)

1. Three Comfy instances **or** single Wan on `:8188` (chain uses **one** job at a time).
2. Compare tab → **Long-form segments** → mode **Chain**.
3. Candidate **wan22_14b**, base prompt, **segment 4 s**, **target 12 s** (3 segments).
4. Run batch; watch job output for `chain_conditioning`: `tail_24f` vs `single_frame_fallback`.
5. Inspect manifest:

```bash
cat ~/IT-Capstone/data/film-projects/*/manifest.json | python3 -m json.tool
```

6. Per-segment tails (when chain works):

```bash
ls -la ~/IT-Capstone/data/film-projects/*/segments/001/tail_24f.mp4
```

---

## Part 5 — Optional hardening

### VWaitForVRAM (Comfy-side memory gate)

1. Install custom node pack providing **VWaitForVRAM**.
2. Place it **upstream** of heavy model loaders in **both** T2V and I2V exports.
3. Set **`min_free_gb`** ≈ **20** (match `memory_slush_gb`).
4. Re-export API JSON.

### Filename / injection reference (for debugging)

Workbench code references:

- Tail inject: `film_pipeline/comfy_client.py` — titles `Tail ReferenceVideo`, `LoadVideo`, etc.
- Tail extract: `film_pipeline/segment_tail.py` — 24 frames default
- Chain orchestration: `film_pipeline/segment_run.py`

If injection misses your node, fix the **Title** in Comfy to include **`Tail`** or **`ReferenceVideo`**, re-export, restart Workbench.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|----------------|-----|
| Chain segment 1 fails immediately | Prior MP4 not found | Set `COMFY_OUTPUT_DIR`; confirm segment 0 output path resolves |
| “Cannot resolve prior segment output” | Wrong output root | `COMFY_OUTPUT_DIR=/opt/ai/ComfyUI/output` (your path) |
| I2V ignores tail | No matching loader title | Add **`Tail ReferenceVideo`** or **`Tail ReferenceImage`**; re-export |
| LoadImage + `.mp4` error | MP4 injected into image loader | Use Path A (LoadVideo) or Path B PNG fallback |
| Tail extract fails | Segment &lt; 24 frames | Use ≥1 s @ 24 fps segments (96 frames for 4 s) |
| Wrong model / OOM | T2V weights in I2V graph | Swap to **I2V** checkpoints in I2V export |
| Workbench still uses 5B TI2V | Old `chain_i2v_workflow` | Update `spark.yaml` to `i2v_14b_chain.json` |

---

## Summary diagram

```mermaid
flowchart TB
  subgraph seg0 [Segment 0 T2V]
    T2V[t2v_14b_production.json]
    MP0[segment_0.mp4]
    T2V --> MP0
  end
  subgraph bridge [Workbench chain bridge]
    FF[ffmpeg last 24 frames]
    TAIL[tail_24f.mp4]
    MP0 --> FF --> TAIL
  end
  subgraph segN [Segment N I2V]
    LV[Tail ReferenceVideo]
    LF[last frame image]
    I2V[i2v_14b_chain.json]
    MPN[segment_N.mp4]
    TAIL --> LV --> LF --> I2V --> MPN
  end
```

When Path B (image only) is used, replace `Tail ReferenceVideo` → **`Tail ReferenceImage`** with `tail_last.png` instead of the middle video branch.
