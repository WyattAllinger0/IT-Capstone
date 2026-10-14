# DGX Spark — Ubuntu setup (Comfy + Film Workbench)

Install path for Team 8 **Spark** leg: LTX-2.3, Hunyuan, large Wan tiers. Adjust paths if your lab uses a different layout.

**Operations after install:** [operations-guide.md](./operations-guide.md) § DGX Spark.

---

## Prerequisites

- Ubuntu on DGX Spark (ARM64 + NVIDIA stack per lab image)
- Git, Python 3.11+, `nvidia-smi` working
- Network: Tailscale or VPN if Events store runs on another host
- Disk: plan 100+ GB for Spark-only weights (in addition to Wan repacks if duplicated)

---

## Directory layout (recommended)

```text
/opt/ai/
  ComfyUI/              # portable or git install — team convention
  film-models/
    diffusion_models/
    text_encoders/
    vae/
    output/
~/IT-Capstone/          # git clone of capstone repo
```

---

## 1. ComfyUI

1. Install ComfyUI build that supports your Spark CUDA stack (follow Comfy + lab notes for ARM).
2. Place under `/opt/ai/ComfyUI` (or symlink).
3. Create `/opt/ai/ComfyUI/ComfyUI/extra_model_paths.yaml` (adjust if app root differs):

```yaml
film_capstone:
    base_path: /opt/ai/film-models/
    is_default: true
    diffusion_models: diffusion_models/
    text_encoders: text_encoders/
    vae: vae/
```

4. Start Comfy bound to localhost or lab policy, port **8188**:

```bash
cd /opt/ai/ComfyUI
./run_nvidia_gpu.sh   # or python main.py — match your bundle
```

Verify: `curl -s http://127.0.0.1:8188/system_stats | head`

---

## 2. Model weights

Download **Spark catalog** candidates per [`config/model-catalog.yaml`](../../config/model-catalog.yaml) (`ltx23`, `hunyuan`, etc.) using Hugging Face CLI:

```bash
python3 -m venv ~/.venv-hf && source ~/.venv-hf/bin/activate
pip install huggingface_hub
hf auth login   # if needed
```

Use Comfy-Org repacks where available; place files in `/opt/ai/film-models/` mirroring 5070 layout. Export API workflows into repo `workflows/ltx23/`, `workflows/hunyuan/`, etc.

Wan 2.1 / 2.2 can reuse same repack filenames as 5070 if you run Wan comparisons on Spark.

---

## 3. Film Workbench repo

```bash
git clone <team-remote> ~/IT-Capstone
cd ~/IT-Capstone
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`:

```bash
FILM_STACK_PROFILE=spark
COMFYUI_URL=http://127.0.0.1:8188
EVENTS_STORE_URL=http://127.0.0.1:8788   # or team central URL
EVENTS_API_KEY=<long-random-shared-secret>
REPO_ROOT=.
```

---

## 4. Run services (tmux example)

```bash
cd ~/IT-Capstone
source .venv/bin/activate
export PYTHONPATH=src REPO_ROOT=.

# pane 1 — Events
uvicorn film_pipeline.events_server:app --host 127.0.0.1 --port 8788

# pane 2 — Workbench
uvicorn workbench.app:app --host 0.0.0.0 --port 8787

# pane 0 — Comfy (see above)
```

For team-wide events, run Events on one stable host; set every machine’s `EVENTS_STORE_URL` to that base URL.

Optional **systemd** unit files: wrap the same commands with `WorkingDirectory=~/IT-Capstone` and `Environment=PYTHONPATH=src`.

---

## 5. Firewall / access

- Bind Workbench to lab VLAN or Tailscale interface if operators connect remotely.
- Do not expose `EVENTS_API_KEY` in public repos.
- Comfy `:8188` should not be world-routable without auth fronting.

---

## 6. Verify Spark leg

1. http://`<spark-host>`:8787 → health green  
2. Compare → profile **spark** → **smoke_one** → one candidate → Run comparison  
3. Compare → **midterm** → spark candidates → export CSV  
4. Merge CSV with 5070 exports for Phase 1 deck  

---

## 7. Differences from 5070

| Topic | 5070 | Spark |
|-------|------|-------|
| OS | Windows portable Comfy | Ubuntu |
| Profile id | `5070` | `spark` |
| Extra models | — | LTX, Hunyuan |
| Wall time / VRAM | RTX 5070 12 GB | Different GPU — footnote in slides |
