# Film Workbench — local setup

## Quick start (code)

```bash
cd IT-Capstone
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env — set EVENTS_API_KEY to a long random string
chmod +x scripts/sync-events.sh
```

## Run services

```bash
export PYTHONPATH=src
export REPO_ROOT=.

# Terminal 1 — Events API
uvicorn film_pipeline.events_server:app --host 127.0.0.1 --port 8788

# Terminal 2 — Workbench UI
uvicorn workbench.app:app --host 127.0.0.1 --port 8787
```

Open http://127.0.0.1:8787

## Windows 5070 layout (recommended)

Keep the git repo on `C:` (~250 GB free is enough). Install Comfy and weights under:

- `C:\AI\ComfyUI`
- `C:\AI\film-models\{diffusion_models,text_encoders,vae,output}`

Use `extra_model_paths.yaml` in Comfy if models live outside the Comfy tree.

**Operator runbooks:** [operations-guide.md](./operations-guide.md) (general + 5070 + Spark), [phase1-5070-operator.md](./phase1-5070-operator.md) (checklist). Model download: `scripts/download-wan-5070.ps1`. Validate workflows: `python scripts/lint-workflow-export.py`.

PowerShell quick start:

```powershell
cd C:\Users\walli\IT-Capstone
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
$env:PYTHONPATH="src"
$env:REPO_ROOT="."
```

## ComfyUI + models (manual)

1. Install [ComfyUI Wan 2.2](https://docs.comfy.org/tutorials/video/wan/wan2_2) on your GPU machine (`:8188`).
2. Download **preview** weights (~18 GB total) from [Wan_2.2_ComfyUI_Repackaged](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged):
   - `wan2.2_ti2v_5B_fp16.safetensors` → `models/diffusion_models/`
   - `umt5_xxl_fp8_e4m3fn_scaled.safetensors` → `models/text_encoders/`
   - `wan2.2_vae.safetensors` → `models/vae/`
3. In ComfyUI, load the Wan 2.2 5B template, **Save (API Format)** → replace `workflows/wan22/ti2v_5b_smoke.json` in this repo.
4. Set `COMFYUI_URL` in `.env` (use `ssh -L 8188:127.0.0.1:8188 user@lab-host` when driving remote ComfyUI from a Mac).

## Ollama (agent mode)

```bash
ollama pull qwen2.5:7b
```

Set `OLLAMA_URL` and `OLLAMA_MODEL` in `.env`. Optionally set `VLM_MODEL` when rubric/scoring uses a different vision model than the planner LLM. Install Kulla substrate: [kulla-substrate.md](kulla-substrate.md). Then set `KULLA_ENABLED=true` when desired.

## Health checks

`GET /api/health` on the workbench (`:8787`) reports HTTP reachability only:

| Field | Meaning |
|-------|---------|
| `comfyui` | `GET {COMFYUI_URL}/system_stats` returned 200 |
| `lm` | `GET {OLLAMA_URL}/api/tags` returned 200 |
| `events_store` | Events API `/v1/health` returned 200 |

No generation is required to validate Comfy or Ollama wiring.

## Comfy output paths in events

After a smoke run, `video_gen` events may include `output_path` inside the stored payload (flattened from `extra`). The workbench parses ComfyUI **history** best-effort: it walks `outputs[*].gifs`, `videos`, then `images` for the first filename. Workflow-specific node layouts may omit `output_path`; check ComfyUI's output folder or history JSON when missing.

## Central events on another host

Run `uvicorn film_pipeline.events_server:app` on Spark or your home PC; set every client's `EVENTS_STORE_URL` to that base URL (Tailscale recommended). Use the **same** `EVENTS_API_KEY` everywhere.

## Spool sync

If the Events API was down during a run, pending files remain under `data/spool/pending/`. Drain them with:

```bash
./scripts/sync-events.sh
```

Exit code `0` means no pending files remain.

## Results tab (Ticket B)

- **Tabs:** Direct (generate), Usage (events table), **Results** (proposal tables + Chart.js).
- **Empty charts:** Normal until `video_gen` / `rubric_score` events exist or `data/eval/rubric-scores.csv` has rows.
- **Figure 1:** `workbench/static/proposal/figure-1-workflow.png` is a **placeholder** (gray bar). Replace with an export from the team proposal PDF when available; update caption in `config/proposal/tables.yaml` if needed.
- **Rubric:** Results form → `POST /api/rubric` appends CSV under `data/eval/` and emits `rubric_score` to the events store.
- **Export:** Results → **Export report CSV** → `GET /api/reports/export.csv`.

## Experiment metadata checklist (operator — Ticket E)

Use this when running capstone A/B sessions (not automated by agents).

1. **Prompting variants:** `config/prompting-variants.yaml` defines five PDF-aligned strategies. Workbench loads them on **Direct**, **Film**, and **Compare** (metadata on comparison events).
2. **Scene ID convention:** Use one stable id per story beat (e.g. `capstone-s03`). For A/B, keep `scene_id` identical and change `prompting_variant` and/or `condition` between runs.
3. **Conditions on emits:** `direct` (smoke), `agentic` (plan + clip / Film tab), `commercial` (external baseline tag), `comparison` (model batch). Usage table columns: condition, scene, candidate, variant.
4. **Human effort:** Results → **Log human effort** → `POST /api/human-effort` (`human_effort` events). Confirm row appears in **Export report CSV**.
5. **Rubric import (optional):** External viewer CSV with header matching `data/eval/rubric-scores.csv` → `POST /api/rubric/import` (append only).
6. **Charts:** After tagged `video_gen` events exist, refresh **Results** → *Agentic vs direct* should split GPU seconds by condition (`agentic*` vs `direct`).

## Manual acceptance (operator)

See [BUILD-workbench-phase1](../tickets/BUILD-workbench-phase1.md) section C2.
