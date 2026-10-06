---
id: BUILD-workbench-phase1
title: Film Workbench Phase 1 (UI, events store, smoke + optional agent)
status: code-complete
owner: wyatt
phase: 1
due: 2026-10-16
agent_suite_tier: BUILD-standard
---

# BUILD-workbench-phase1

## Goal

Ship a clone-and-run **Film Workbench** in IT-Capstone: profile + Wan **tier** selector, smoke video generation via ComfyUI API, optional Ollama “Plan + clip”, **team-wide usage** via central Events API with **lossless spool sync** (no lost events, no duplicate `event_id`). Works **with or without** Kulla substrate.

## Out of scope

- Committing model weights to git
- DGX Spark ARM ComfyUI image (document only)
- Kulla substrate install (optional config only)
- Full capstone film / rubric A/B (Phase 3)

---

## A. Automated build tasks (agent)

### A1. Repository layout

- `workbench/static/` — host profile dropdown, tier dropdown (filtered), prompt/seed, generate buttons, usage table
- `workbench/app.py` — FastAPI on `:8787`
- `src/film_pipeline/` — `profiles`, `comfy_client`, `ollama_client`, `kulla_session`, `ledger`, `events_server`, `settings`
- `config/model-catalog.yaml`, `config/profiles/*.yaml`, `config/ledger.yaml`, `config/kulla.yaml`
- `.env.example`
- `requirements.txt`, `tests/`, `scripts/sync-events.sh`

### A2. Central events store

- `POST /v1/events` — `UNIQUE(event_id)`; **201** inserted, **200** duplicate
- `GET /v1/events`, `GET /v1/summary`
- Spool: `data/spool/pending/{event_id}.json` → ACK after success

### A3. Workbench API

- `GET /api/profiles`, `GET /api/models?profile=`
- `GET /api/ledger`, `POST /api/generate/smoke`, `POST /api/generate/agent`, `GET /api/health`

### A4. Docs

- `context.md`, `docs/product/*`, `docs/runbooks/workbench-local.md`

---

## B. Manual steps (operator)

### B1. Python environment

```bash
cd /path/to/IT-Capstone
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`:

| Variable | Example | Notes |
|----------|---------|--------|
| `FILM_STACK_PROFILE` | `5070` or `mac` | Your machine |
| `COMFYUI_URL` | `http://127.0.0.1:8188` | Or lab/Spark tunnel |
| `EVENTS_STORE_URL` | `http://127.0.0.1:8788` | Store host |
| `EVENTS_API_KEY` | long random string | Same on store + clients |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | Agent mode |
| `KULLA_ENABLED` | `false` | Until substrate ticket |

### B2. ComfyUI (GPU host)

Follow [ComfyUI Wan 2.2](https://docs.comfy.org/tutorials/video/wan/wan2_2) on the machine running `:8188`.

### B3. Download models (~18 GB preview, not git)

From [Wan_2.2_ComfyUI_Repackaged](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged):

| File | Folder | ~Size |
|------|--------|-------|
| `wan2.2_ti2v_5B_fp16.safetensors` | `models/diffusion_models/` | 10 GB |
| `umt5_xxl_fp8_e4m3fn_scaled.safetensors` | `models/text_encoders/` | 6.7 GB |
| `wan2.2_vae.safetensors` | `models/vae/` | 1.4 GB |

Export Wan 2.2 5B workflow → `workflows/wan22/ti2v_5b_smoke.json`. Verify one clip in ComfyUI.

### B4. Ollama

```bash
ollama pull qwen2.5:7b
```

### B5. Run services

```bash
# Terminal 1
PYTHONPATH=src uvicorn film_pipeline.events_server:app --host 0.0.0.0 --port 8788

# Terminal 2
PYTHONPATH=src uvicorn workbench.app:app --host 0.0.0.0 --port 8787
```

Open `http://127.0.0.1:8787`.

### B6. Mac → lab tunnel

```bash
ssh -L 8188:127.0.0.1:8188 user@lab-4090
```

### B7. Kulla (later)

Set `KULLA_ENABLED=true` and fill `config/kulla.yaml` when substrate is installed.

---

## C. Testing

### C1. Automated

```bash
pytest tests/ -q
python -m compileall src/film_pipeline workbench
./scripts/sync-events.sh
```

### C2. Manual acceptance

- [ ] **J-P0-WB-001:** Smoke generate; `video_gen` event in central store
- [ ] **J-P0-WB-002:** Offline spool → sync; no duplicate events
- [ ] **J-P0-WB-003:** Agent generate with Kulla off; token fields present
- [ ] Profile change filters tier list

---

## D. Definition of done

pytest green, manual checklist complete on one GPU host, runbook matches reality, `session-handoff.md` updated.

## E. Run in Cursor

**Execute BUILD-workbench-phase1** — implement A, operator runs B, verify C.
