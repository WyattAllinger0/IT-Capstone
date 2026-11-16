# DGX Spark — Phase 1 operator runbook

Team 8 capstone: install ComfyUI and weights on the **DGX Spark**, run **production-grade** Phase 1 model comparisons, and expose Workbench to the team (remote access + OneDrive clips).

**Related docs:** [operations-guide.md](./operations-guide.md) · [model-comparison.md](./model-comparison.md) · [workbench-local.md](./workbench-local.md)  
**Generation numbers (machine-readable):** [`config/spark-generation-spec.yaml`](../../config/spark-generation-spec.yaml)

**Parallel Compare + segment deploy (commands):** [spark-parallel-deploy.md](./spark-parallel-deploy.md)

---

## 0. Scope and assumptions

| Topic | Decision |
|-------|----------|
| **5070 leg** | **Frozen** — Wan 2.1 + Wan 2.2 **5B** midterm already run at consumer POC. Do not rerun unless comparison methodology changes. |
| **Spark leg** | **Production** comparison for **LTX-2.3**, **HunyuanVideo**, **Wan 2.2 T2V 14B** (not the 5B TI2V workflow used on 5070). |
| **Prompt set** | Same [`midterm`](../../config/comparison-prompts.yaml) as 5070 (3 cafe prompts, seed 101). |
| **OS** | Ubuntu on Spark (ARM64 + NVIDIA stack per lab image). Do **not** copy the Windows portable Comfy bundle from the 5070 PC. |
| **Repo gaps** | Export API workflows on Spark for `ltx23`, `hunyuan`, and `wan22_14b`; commit JSON under `workflows/` when stable. Placeholder paths exist in [`config/model-catalog.yaml`](../../config/model-catalog.yaml) until then. |

---

## 1. Pre-flight (before touching Spark)

### Accounts and access

- Mizzou `@umsystem.edu` (OneDrive / M365)
- [Hugging Face](https://huggingface.co/) account — `pip install huggingface_hub` then `hf auth login`
- Git access to the IT-Capstone repo
- SSH login to Spark (username/host from lab — placeholders below: `USER@SPARK_HOST`)

### Ask lab IT + DoIT (track answers)

| Question | Why |
|----------|-----|
| May we install ComfyUI + HF downloads on the Spark node? | Software policy |
| Outbound HTTPS to `huggingface.co`? | Model downloads |
| Firewall: inbound **8787** (Workbench) on lab VLAN? | Team browser access |
| Off-campus: **MU Cisco VPN** enough to reach Spark? | [VPN](https://doit.missouri.edu/services/internet-network/virtual-private-network/) |
| May we run **OneDrive sync** (e.g. [abraunegg/onedrive](https://github.com/abraunegg/onedrive)) on lab hardware? | Shared clips |
| Is **Tailscale** or other mesh VPN allowed? | Optional remote path |

### Disk

Plan **200+ GB** free under `/opt/ai` (Wan 14B pair ~29 GB fp8 + LTX + Hunyuan + Comfy + outputs).

### From 5070 (later, not blocking first smoke)

- Frozen **Phase 1 CSV** export from Compare
- Optional: migrate `model_comparison` events to Spark Events store (see §7)

---

## 2. Filesystem layout

```text
/opt/ai/
  ComfyUI/                      # git clone — see §4
  film-models/
    diffusion_models/
    text_encoders/
    vae/
    output/                     # local staging (fast writes)
      video/

~/OneDrive-UniversityofMissouri/   # after §8 sync client
  IT Capstone/
    team-output/                # YOU create + share with team
      video/                    # symlink or copy target for clips

~/IT-Capstone/                  # git clone of capstone repo
  .venv/
  .env
  data/                         # events DB, rubric CSV (local; do not OneDrive-sync SQLite)
```

### `extra_model_paths.yaml`

Create under the Comfy **application** root (`/opt/ai/ComfyUI/extra_model_paths.yaml`). Do **not** add `is_default:` — Comfy 0.40 treats boolean values as paths and crashes on startup.

```yaml
film_capstone:
    base_path: /opt/ai/film-models/
    diffusion_models: diffusion_models/
    text_encoders: text_encoders/
    vae: vae/
```

### Permissions

- Prefer a dedicated Unix user (e.g. `capstone`) owning `/opt/ai` and `~/IT-Capstone`.
- Verify: `touch /opt/ai/film-models/output/video/.write_test && rm …`

---

## 3. System dependencies

```bash
sudo apt update
sudo apt install -y git python3 python3-venv python3-pip python3.12-dev build-essential ffmpeg tmux curl
nvidia-smi   # must show GPU
```

### Film Workbench repo

```bash
git clone <your-remote-url> ~/IT-Capstone
cd ~/IT-Capstone
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `~/IT-Capstone/.env`:

```bash
FILM_STACK_PROFILE=spark
REPO_ROOT=.
COMFYUI_URL=http://127.0.0.1:8188
EVENTS_STORE_URL=http://127.0.0.1:8788
EVENTS_API_KEY=<long-random-shared-secret>
```

Use the **same** `EVENTS_API_KEY` on every machine that posts to this Events store.

With `FILM_STACK_PROFILE=spark`, Compare batches use [`config/profiles/spark.yaml`](../../config/profiles/spark.yaml): **6h** max wait (`comfy_comparison_timeout_s: 21600`) and **5 s** history polling (`comfy_comparison_poll_s: 5`). Poll interval only affects how often Workbench checks Comfy—not generation speed; a single history GET every few seconds is negligible next to a multi-hour render, and it means a failed job is recorded within seconds instead of minutes. Override via `COMFY_COMPARISON_TIMEOUT_S` / `COMFY_COMPARISON_POLL_S` in `.env` if needed; **restart Workbench** after `.env` changes.

---

## 4. ComfyUI (Spark / ARM64)

1. Follow [ComfyUI install](https://github.com/comfyanonymous/ComfyUI) for **Linux + your lab CUDA/PyTorch** build (ARM64 wheels — match lab image; do not assume x86 instructions).
2. Clone under `/opt/ai/ComfyUI` (or symlink).
3. Install **custom nodes** required by upstream templates:
   - **Wan 2.2 14B T2V:** [Comfy Wan 2.2 tutorial](https://docs.comfy.org/tutorials/video/wan/wan2_2)
   - **LTX-2.3:** [LTX docs](https://docs.ltx.video/open-source-model/getting-started/system-requirements) + Comfy template from Lightricks/community
   - **HunyuanVideo:** Comfy community template + model card on Hugging Face
4. Start Comfy (bind **127.0.0.1** unless lab policy allows LAN):

```bash
cd /opt/ai/ComfyUI
# use lab-approved launcher, e.g.:
python main.py --listen 127.0.0.1 --port 8188
```

Verify:

```bash
curl -s http://127.0.0.1:8188/system_stats | head
```

---

## 5. Model downloads

Use a venv with `huggingface_hub` (`hf` CLI). **Do not commit weights to git.**

**One-shot script (copy or `git pull` on Spark):** [`scripts/download-spark-models.sh`](../../scripts/download-spark-models.sh)

```bash
cd ~/IT-Capstone
hf auth login   # once
source .venv/bin/activate
pip install -U huggingface_hub
bash scripts/download-spark-models.sh
```

Use `tmux` for multi-hour downloads. Do not email heredocs — attach the script file or `scp` from your Mac.

### Wan 2.2 T2V 14B (production)

Repack: [`Comfy-Org/Wan_2.2_ComfyUI_Repackaged`](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged)

| File | Destination under `/opt/ai/film-models/` |
|------|------------------------------------------|
| `split_files/diffusion_models/wan2.2_t2v_high_noise_14B_fp8_scaled.safetensors` | `diffusion_models/` |
| `split_files/diffusion_models/wan2.2_t2v_low_noise_14B_fp8_scaled.safetensors` | `diffusion_models/` |
| `split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors` | `text_encoders/` |
| `split_files/vae/wan_2.1_vae.safetensors` (or `wan2.2_vae` per template) | `vae/` |

Example:

```bash
source ~/.venv-hf/bin/activate  # or IT-Capstone .venv with huggingface_hub
REPO=Comfy-Org/Wan_2.2_ComfyUI_Repackaged
FM=/opt/ai/film-models

hf download $REPO split_files/diffusion_models/wan2.2_t2v_high_noise_14B_fp8_scaled.safetensors \
  --local-dir /tmp/wan-dl
mv /tmp/wan-dl/split_files/diffusion_models/wan2.2_t2v_high_noise_14B_fp8_scaled.safetensors \
  $FM/diffusion_models/

# Repeat for low_noise 14B, text encoder, VAE
```

In Comfy UI, load the official **Wan 2.2 14B Text-to-Video** template, confirm one manual clip, then **Save (API Format)** →  
`~/IT-Capstone/workflows/wan22/t2v_14b_production.json`

**Chain segments (24-frame tail + I2V):** [wan22-chain-workflow-workbook.md](./wan22-chain-workflow-workbook.md)

### LTX-2.3

Follow the current ComfyUI + LTX open-source guide for file names and folders. Place weights under `/opt/ai/film-models/` per template. Export API JSON → `workflows/ltx23/t2v_smoke.json` (or `t2v_production.json` if you rename).

### HunyuanVideo

Follow the Comfy template you validate on Spark (e.g. `Tencent/HunyuanVideo` or repack used in lab). Export API JSON → `workflows/hunyuan/t2v_smoke.json`

### After each export

```bash
cd ~/IT-Capstone
source .venv/bin/activate
export PYTHONPATH=src REPO_ROOT=.
python scripts/lint-workflow-export.py
git add workflows/   # when ready
```

**Gate:** one successful **manual** Comfy clip per model before any Workbench Compare batch.

---

## 6. Production generation spec (Spark)

**Terminology:** **steps** = KSampler steps in Comfy (not Workbench prompt-queue **iterations**).

| Tier | Host | Resolution | Frames @ fps | Steps | CFG |
|------|------|------------|--------------|-------|-----|
| Consumer POC | 5070 | 832×480 | 101 @ 24 | 30 | 6 |
| **Spark production (Phase 1)** | DGX | **1280×720** | **121 @ 24** | **40** | **6.5** |

Canonical copy: [`config/spark-generation-spec.yaml`](../../config/spark-generation-spec.yaml)

**OOM fallback:** 1024×576 — document in slide footnote if used.

**Fair comparison process:**

1. Tune **Wan 14B** in Comfy to production table values.
2. Align **LTX** and **Hunyuan** graphs to the **same** width/height/frames/steps/CFG where the architecture allows.
3. Re-export all three API workflows; run `lint-workflow-export.py`.
4. Record exact `sampler_name` / `scheduler` in the appendix at the bottom of this file after first export.

**Slide footnote:** 5070 Wan 2.1 / 2.2 **5B** @ consumer POC; Spark LTX / Hunyuan / Wan 2.2 **14B** @ production spec.

---

## 7. Workbench + Events on Spark

Start order every session:

```bash
cd ~/IT-Capstone && source .venv/bin/activate
export PYTHONPATH=src REPO_ROOT=.

# Terminal 0 — Comfy (§4)
# Terminal 1 — Events
uvicorn film_pipeline.events_server:app --host 127.0.0.1 --port 8788

# Terminal 2 — Workbench (0.0.0.0 if teammates hit Spark IP on campus VLAN)
uvicorn workbench.app:app --host 0.0.0.0 --port 8787
```

Health: open Workbench → indicators green for Comfy + events, or `curl -s http://127.0.0.1:8787/api/health | jq`

**Canonical events:** keep `data/events.db` on Spark. Other machines set `EVENTS_STORE_URL` to Spark’s Events URL (via tunnel or VLAN) and the same `EVENTS_API_KEY`. Drain spool: `./scripts/sync-events.sh`

**tmux:** recommended for multi-hour Compare jobs.

---

## 8. OneDrive (your school account + team folder)

Microsoft does not ship a native Linux OneDrive client like macOS `CloudStorage`. Use:

- **[OneDrive Client for Linux](https://github.com/abraunegg/onedrive)** (recommended for M365 / Business) — supports shared folders
- Alternative: **onedriver** (FUSE, on-demand)

### Setup (abraunegg pattern)

1. Install per [project docs](https://github.com/abraunegg/onedrive/blob/master/docs/usage.md) (Ubuntu package or build).
2. First sync: `onedrive --synchronize` — complete browser login for `@umsystem.edu`.
3. Enable monitor: `onedrive --monitor` under **systemd user** (keeps uploads running).
4. In OneDrive web, create **`IT Capstone/team-output/`** and **share** with teammates.
5. On Spark, confirm path, e.g. `~/OneDrive-UniversityofMissouri/IT Capstone/team-output/video/`. The watch script `scripts/watch-clips-to-onedrive.sh` copies clips to `~/OneDrive/IT Capstone/team-output/video`; the `OneDrive-UniversityofMissouri` path is historical.

### Comfy / Workbench outputs

- **Recommended:** Comfy writes to `/opt/ai/film-models/output/video/` (fast local disk).
- **Sync to team:** periodic `rsync` or `mv` finished `*.mp4` into `team-output/video/` with names like `wan22_14b_midterm_0.mp4` (Workbench sets `filename_prefix` under `output/video/`).
- **Large uploads:** write to `.part` locally, then `mv` to OneDrive path when complete so teammates do not see half-uploaded files.
- **Do not** sync `~/IT-Capstone/data/events.db` or rubric SQLite paths via OneDrive.

---

## 9. Remote access (MacBook and team)

```mermaid
flowchart LR
  Mac[MacBook]
  VPN[MU VPN optional]
  Spark[DGX Spark]
  Mac --> VPN
  VPN --> Spark
  Mac -->|SSH tunnel| Spark
```

| ID | Approach | When | How to test from Mac |
|----|----------|------|----------------------|
| A | Campus LAN | On-site / eduroam to lab VLAN | `http://SPARK_IP:8787` |
| B | MU VPN + LAN | Off-campus | Connect [Cisco VPN](https://doit.missouri.edu/services/internet-network/virtual-private-network/) → same URL |
| C | **SSH local forward (recommended)** | Workbench not public | `ssh -L 8787:127.0.0.1:8787 -L 8788:127.0.0.1:8788 USER@SPARK_HOST` then `http://127.0.0.1:8787` |
| D | SSH + Comfy | Debug Comfy UI | Add `-L 8188:127.0.0.1:8188` → `http://127.0.0.1:8188` |
| E | Tailscale / mesh | If lab approves | Install on Spark + Mac; browse `http://TAILSCALE_IP:8787` |
| F | OneDrive / SFTP only | Clip pickup | **Not** sufficient for Compare or rubric — use C or A/B |

**Recommended default:** Spark runs the full stack; operators use **VPN (if needed) + SSH tunnels** to `127.0.0.1:8787` on the Mac; clips land in **shared OneDrive**.

### MacBook smoke (remote)

1. Open tunnel (row C).
2. Workbench Compare → profile **spark** → health green.
3. `smoke_one` → one candidate (e.g. **wan22_14b**).
4. Confirm Usage event + MP4 in OneDrive `team-output/video/`.
5. Teammate opens shared folder on their Mac (Finder → OneDrive).

---

## 10. Smoke test ladder

| Step | Action | Pass |
|------|--------|------|
| S1 | `nvidia-smi`, Comfy `system_stats` | GPU OK |
| S2 | Manual Comfy clip ×3 (Wan 14B, LTX, Hunyuan) | MP4 each |
| S3 | Workbench `/api/health` | Comfy + events OK |
| S4 | Compare **`smoke_one`** × each of **ltx23**, **hunyuan**, **wan22_14b** | 3× `model_comparison` ok |
| S5 | Repeat S4 from Mac via SSH tunnel | Same |

---

## 11. Phase 1 midterm completion (Spark)

Uses [`midterm`](../../config/comparison-prompts.yaml): 3 prompts × seed 101.

1. Comfy + Events + Workbench running (§7).
2. Workbench → **Compare** → profile **spark** → prompt set **midterm**.
3. Candidates: **ltx23**, **hunyuan**, **wan22_14b** (14B workflow).
4. **Run comparison** (async). **9 jobs** total — leave tab open; watch `run k/n` progress.
5. **Refresh results** — wall time, VRAM, resolution filled where `nvidia-smi` available.
6. **Score** clips (5-dimension rubric on Compare tab); export rubric via team process.
7. **Export Phase 1 CSV**; merge with **frozen 5070 CSV** for slides (note consumer vs production spec).
8. Copy/sync `*_midterm_*` clips to OneDrive `team-output/video/`.

**Done when:** nine runs recorded, CSV exported, clips in shared folder, at least one remote teammate can access Workbench (tunnel) or shared OneDrive.

### Optional API

```bash
curl -s -X POST http://127.0.0.1:8787/api/comparison/run \
  -H "Content-Type: application/json" \
  -d '{"profile":"spark","candidate_ids":["ltx23","hunyuan","wan22_14b"],"prompt_set_id":"midterm","async_job":true}'
```

---

## 12. Troubleshooting

| Symptom | Check |
|---------|--------|
| Compare 502 | Comfy down; `COMFYUI_URL` |
| Events 401 | `EVENTS_API_KEY` mismatch — restart Events + Workbench |
| OOM / CUDA OOM | Lower to 1024×576; fewer frames; close other GPU jobs |
| Missing workflow file | Export API JSON; update `model-catalog.yaml` paths |
| `lint-workflow-export.py` fails | Positive CLIP node title contains `Positive` |
| Empty VRAM column | `nvidia-smi` on PATH |
| SSH tunnel drops mid-job | Use tmux on Spark; rerun failed rows only |
| OneDrive stuck | Local disk full; check `onedrive --monitor` logs |
| Wrong model on wan22 | Spark must use **wan22_14b** candidate, not 5070 5B TI2V |
| Compare failed `did not finish within 1800s` but Comfy still running | Old Workbench timeout; `git pull` for profile 6h wait, or set `COMFY_COMPARISON_TIMEOUT_S=21600` and restart Workbench |
| LTX/Hunyuan fail at text encode, `Python.h: No such file` | Install `python3.12-dev` + `build-essential` (§3); restart Comfy; first encode may JIT-compile Triton ~1–3 min |

---

## Appendix A — Sampler record (fill after first Wan 14B export)

| Field | Value |
|-------|--------|
| sampler_name | _e.g. uni_pc_ |
| scheduler | _e.g. simple_ |
| notes | _any model-specific nodes_ |

---

## Appendix B — Placeholders to replace

| Placeholder | Your value |
|-------------|------------|
| `SPARK_HOST` | Lab hostname or IP |
| `USER` | SSH username |
| `<your-remote-url>` | Git remote for IT-Capstone |
