# Wan 2.2 T2V 14B burst — operator guide (text-only, story beats)

Use this for **Burst** when prompts change scenes or props (e.g. penguin makes wings, then tries to fly). Each clip is **text-to-video only** — no reference still.

**Related:** [wan22-chain-workflow-workbook.md](./wan22-chain-workflow-workbook.md) Part 1 (T2V export), [spark-parallel-deploy.md](./spark-parallel-deploy.md), [`config/profiles/spark.yaml`](../../config/profiles/spark.yaml) `burst_defaults`.

Optional locked-frame burst (hero still): [wan22-reference-burst-workflow.md](./wan22-reference-burst-workflow.md) and candidate `wan22_14b_i2v`.

---

## What runs

| Item | Value |
|------|--------|
| Candidate | `wan22_14b` |
| Workflow | `workflows/wan22/t2v_14b_production.json` (you export on Spark) |
| Reference image | **Not used** (ignored if filled in UI) |
| Parallelism | 3 clips in flight (`comparison_parallelism`, ports 8188 / 8191 / 8192) |
| Output layout | Same as before: `video/<run>/pNN_<slug>/…` |

---

## On Spark — checklist

### 1. Pull code + deps

```bash
cd ~/IT-Capstone
git pull
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. `.env`

```bash
FILM_STACK_PROFILE=spark
COMFYUI_URL=http://127.0.0.1:8188
COMFY_OUTPUT_DIR=/opt/ai/ComfyUI/output
EVENTS_STORE_URL=http://127.0.0.1:8788
EVENTS_API_KEY=<your-key>
```

### 3. Export T2V workflow (required once)

If you already have a working **Wan 2.2 14B Text-to-Video** export for Compare/segment 0, reuse it.

Otherwise follow [wan22-chain-workflow-workbook.md](./wan22-chain-workflow-workbook.md) **Part 1**:

- Template **Wan 2.2 14B Text-to-Video** (T2V weights, not I2V).
- Positive CLIP title contains **`Positive`**.
- **SaveVideo** present.
- 1280×720, 121 frames @ 24 fps (or your crunch settings).
- Manual queue once → MP4 on disk.
- **Save (API Format)** → `~/IT-Capstone/workflows/wan22/t2v_14b_production.json`.

```bash
python scripts/lint-workflow-export.py
```

### 4. Three Comfy Wan workers

Same Comfy install, three tmux sessions:

```bash
python main.py --listen 127.0.0.1 --port 8188
python main.py --listen 127.0.0.1 --port 8191
python main.py --listen 127.0.0.1 --port 8192
```

```bash
for port in 8188 8191 8192; do curl -sf "http://127.0.0.1:${port}/system_stats" >/dev/null && echo ok $port; done
```

### 5. Events + Workbench

```bash
cd ~/IT-Capstone && source .venv/bin/activate
export PYTHONPATH=src REPO_ROOT=$PWD
uvicorn film_pipeline.events_server:app --host 127.0.0.1 --port 8788 &
bash scripts/run-workbench.sh
```

Open **http://127.0.0.1:8787** → Health: Comfy + events up.

### 6. Burst tab

1. **Burst** → profile **spark**
2. Candidate **Wan 2.2 T2V 14B (Spark production)** — default from `burst_defaults`
3. Paste **15 prompts**, one per line (cardboard wings, first flight, etc.)
4. Leave reference fields empty (hidden in T2V mode)
5. Optional **max clips** `3` for smoke, then full run
6. **Start burst** → **Stop** when enough takes exist

Clips: `<COMFY_OUTPUT_DIR>/video/<run>/p01_…/`, `p05_…`, etc.  
Manifest: `data/film-projects/bursts/<run>/manifest.json` (`conditioning: t2v`).

### 7. API smoke (optional)

```bash
curl -s -X POST http://127.0.0.1:8787/api/film/burst-run \
  -H "Content-Type: application/json" \
  -d '{
    "profile": "spark",
    "prompts": ["Penguin waddles in snow.", "Penguin tapes cardboard wings."],
    "max_clips": 2
  }'
```

`candidate_id` defaults to `wan22_14b` from profile.

---

## Prompt tips for story beats

- Put **scene, action, and props in the prompt text** — the model will not inherit wings from an earlier clip.
- Keep **character description consistent** across lines (same adjectives for the penguin) so takes are easier to compare.
- Burst does **not** stitch a story arc; you sort **per prompt folder**, then merge winners on the **Merge** tab.

---

## Troubleshooting

| Issue | Check |
|-------|--------|
| Comfy not reachable | Ports 8188+; `.env` |
| Instant failures | Placeholder `t2v_14b_production.json` → export real graph |
| Wrong look / OOM | Lower steps/frames in Comfy export; start with 1 worker |
| Still asks for reference | Candidate should be `wan22_14b`, not `wan22_14b_i2v` |