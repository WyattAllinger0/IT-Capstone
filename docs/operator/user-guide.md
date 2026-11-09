# Film Workbench — user guide

Step-by-step instructions for starting the stack, preparing ComfyUI workflows, and generating clips from the Workbench. No coding required for day-to-day use.

**Technical runbooks (install, VPN, SSH):** [operations-guide.md](../runbooks/operations-guide.md) · [DGX Spark Phase 1](../runbooks/dgx-spark-phase1.md)

---

## 1. Start the app (every session)

Start these **in order**. Leave each window open while you work.

### On the 5070 PC (Windows)

| Step | What to do |
|------|------------|
| 1 | Start **ComfyUI** (double-click `C:\AI\ComfyUI\run_nvidia_gpu.bat` or your usual launcher). Wait until the browser can open Comfy at **http://127.0.0.1:8188**. |
| 2 | Open **PowerShell**, go to the project folder, activate the Python environment: `cd C:\Users\walli\IT-Capstone` then `.\.venv\Scripts\Activate.ps1`. Set `$env:PYTHONPATH="src"` and `$env:REPO_ROOT="."`. |
| 3 | In that window, start the **Events** service: `uvicorn film_pipeline.events_server:app --host 127.0.0.1 --port 8788` |
| 4 | Open a **second** PowerShell window (same folder, venv, `PYTHONPATH`, `REPO_ROOT`). Start the **Workbench**: `uvicorn workbench.app:app --host 127.0.0.1 --port 8787` |
| 5 | Open **http://127.0.0.1:8787** in your browser. At the top, **Health** should show ComfyUI and the events store as reachable. The header line summarizes it; click it to collapse or expand the details. |

### On the DGX Spark (Ubuntu)

| Step | What to do |
|------|------------|
| 1 | Start **ComfyUI** on port **8188** (lab launcher), e.g. from `/opt/ai/ComfyUI`: `python main.py --listen 127.0.0.1 --port 8188` |
| 2 | Open a terminal, `cd ~/IT-Capstone`, run `source .venv/bin/activate`, then `export PYTHONPATH=src REPO_ROOT=.` |
| 3 | Start **Events**: `uvicorn film_pipeline.events_server:app --host 127.0.0.1 --port 8788` |
| 4 | In another terminal (same setup), start **Workbench**: `uvicorn workbench.app:app --host 0.0.0.0 --port 8787` (teammates on campus may use the Spark’s IP instead of localhost). |
| 5 | Open Workbench in the browser. Health should be green for Comfy and events. |

### Working from your Mac or laptop (Spark only - pending, not yet working)

Comfy and Workbench still run **on the Spark**. On your Mac, open an SSH tunnel (replace user and host with lab values):

```bash
ssh -L 8787:127.0.0.1:8787 -L 8788:127.0.0.1:8788 USER@SPARK_HOST
```

Then open **http://127.0.0.1:8787** on the Mac. To open Comfy’s UI for debugging, add `-L 8188:127.0.0.1:8188` and visit **http://127.0.0.1:8188**.

**Optional:** Ollama (for “Plan + clip” and the **Film** tab) is not required for batch **Compare** runs.

---

## 2. ComfyUI workflows — models, settings, export, and Spark placement

The Workbench does not draw the video graph itself. It sends **exported workflow files** (JSON) from this repo to ComfyUI. You tune settings once in Comfy, export, and save the file to the path the Workbench expects.

### Which models we use

| Machine | Models | Role |
|---------|--------|------|
| **5070 PC** | **Wan 2.1** text-to-video (1.3B) | Smaller, fast checks |
| **5070 PC** | **Wan 2.2** text+image-to-video (5B) | Midterm clips on the consumer GPU |
| **DGX Spark** | **Wan 2.2** text-to-video (**14B**) | Production-quality Wan on Spark |
| **DGX Spark** | **LTX-Video 2.3** | Production comparison model |
| **DGX Spark** | **Hunyuan Video** | Production comparison model |

Weights live outside git: **5070** → `C:\AI\film-models\`; **Spark** → `/opt/ai/film-models/` (Comfy is pointed there via `extra_model_paths.yaml`).

### Where to find workflows in ComfyUI (This has already been done - contact Wyatt for help)

1. Open ComfyUI in the browser (**8188**).
2. Use **Load** or the template / workflow menu (wording depends on Comfy version).
3. Pick the **official template** for that model:
   - **Wan 2.1 T2V 1.3B** — Wan 2.1 text-to-video template (Comfy docs / Wan repack on Hugging Face).
   - **Wan 2.2 5B TI2V** — Wan 2.2 **text+image-to-video** template (uses a reference image baked into the graph).
   - **Wan 2.2 14B T2V** — Wan 2.2 **14B text-to-video** template ([Comfy Wan 2.2 tutorial](https://docs.comfy.org/tutorials/video/wan/wan2_2)).
   - **LTX 2.3** — current LTX + Comfy open-source template ([LTX getting started](https://docs.ltx.video/open-source-model/getting-started/system-requirements)).
   - **Hunyuan** — the Comfy community template you validate on Spark (match the model files you downloaded).
4. Click Comfy’s **Run** once and confirm you get an MP4 before exporting for the Workbench. This can take over an hour.

### Settings we care about (set these in the graph before export)

Use **one consistent recipe per machine (across models)** so comparisons are fair. **Change settings as needed for production.**

**5070 (both Wan 2.1 and Wan 2.2 5B) — consumer POC**

| Setting | Value |
|---------|--------|
| Width × height | **832 × 480** |
| Length (frames) | **101** |
| FPS | **24** |
| Steps (sampler) | **30** |
| CFG | **6** |

**DGX Spark (LTX, Hunyuan, Wan 14B) — production** 

| Setting | Value |
|---------|--------|
| Width × height | **1280 × 720** |
| Length (frames) | **121** (~5 seconds at 24 fps) |
| FPS | **24** |
| Steps (sampler) | **40** |
| CFG | **6.5** |

**Where to change them in Comfy:** look for nodes named like **Empty Latent Video** (width, height, frame count), **Video Combine** or **Save Video** (fps), and **KSampler** (steps and CFG). Exact node names vary by template; match the numbers in the tables above for comparisons.

**Prompt node rule:** the main positive text node’s **title** (in node properties) must include the word **Positive** so the Workbench can inject prompts during batch runs.

**Wan 2.2 5B note:** this workflow is **image-to-video**; the reference image is part of the saved graph. Do not swap to a different TI2V layout without re-exporting. Use reference images from previous clips or story bible.

### Export the workflow the Workbench expects

1. After a successful test clip, use Comfy’s menu: **Save (API Format)** — not “Save” for humans only.
2. Save the file to the **exact path** in the repo on that machine:

| Candidate | File path in the IT-Capstone repo |
|-----------|-----------------------------------|
| Wan 2.1 (5070) | `workflows/wan21/t2v_13b_smoke.json` |
| Wan 2.2 5B (5070) | `workflows/wan22/ti2v_5b_smoke.json` |
| Wan 2.2 14B (Spark) | `workflows/wan22/t2v_14b_production.json` |
| LTX 2.3 (Spark) | `workflows/ltx23/t2v_smoke.json` |
| Hunyuan (Spark) | `workflows/hunyuan/t2v_smoke.json` |

3. **5070 repo folder example:** `C:\Users\walli\IT-Capstone\workflows\...`

   **Spark repo folder example:** `~/IT-Capstone/workflows/...`
4. Optional check (Spark or 5070, with venv active):

   `python scripts/lint-workflow-export.py`  
     Fix any errors (missing **Positive** title or save node) and export again.
5. When the team agrees the exports are final, commit the JSON under `workflows/` via git (weights never go in git).

### Putting workflows and models on the Spark

1. **SSH** into the Spark (or work at the console).
2. As needed:
   1. **Pull** the latest repo: `cd ~/IT-Capstone && git pull`.
   2. Place **model files** under `/opt/ai/film-models/` (use `scripts/download-spark-models.sh` for the standard Spark bundle, or follow the Spark runbook for manual downloads).
   3. Copy or re-export each **API workflow JSON** into the `workflows/...` paths in the table above on the Spark checkout.
   4. Restart Comfy if it was already running, then run one **manual** clip per model in Comfy before using the Workbench.

### Where finished clips appear

| Host | Typical folder |
|------|----------------|
| 5070 | `C:\AI\film-models\output\video\` |
| Spark | `/opt/ai/film-models/output/video/` |

Workbench batch runs name files like `wan22_midterm_0.mp4` (model + prompt set + index). Copy finished clips to the team **OneDrive** folder `IT Capstone/team-output/video/` when sharing with the class. Clips will automatically move there on the Spark.

---

## 3. Generate clips in the Workbench

Open **http://127.0.0.1:8787** (or your tunneled URL). Use the tabs at the top.

### Before any batch run

- Confirm **Health** shows Comfy and events as OK (the summary line at the top of the page; click to expand details).
- Long multi-segment clips are made on the **Chain** tab, not Compare. See [operations-guide.md](../runbooks/operations-guide.md#long-form-segments-chain-tab).
- **Score production clips** on the Chain tab under **Production scoring**: pick the same project, enter your name, fill all five rubric columns per shot, **Save all scores**. For Excel, **Download CSV template**, fill scores, then **Import CSV**. A shot **passes** when every dimension is **3 or higher**.
- Pick the **host profile** that matches the machine: **5070** on the PC, **spark** on the DGX.
- Comfy must stay running; **leave the Workbench tab open** until a batch finishes.

### A. Single clip (quick test) — **Direct** tab

Use this to try one prompt without a full model comparison.

1. Open the **Direct** tab.
2. Choose **Host profile** and **Wan tier** (or model options shown for your profile).
3. Type your **Prompt / idea**.
4. Optional: set **Seed** (leave blank for random).
5. Click **Smoke generate**.
6. Check the **Usage** tab for a new row; find the MP4 in Comfy’s `output/video` folder if needed.

**Plan + clip** uses Ollama and is optional; it needs Ollama running and is separate from Phase 1 **Compare** batches.

### B. Capstone model comparison (main path) — **Compare** tab

This runs many clips automatically: each selected **model** × each prompt in a **prompt set**.

1. Open the **Compare** tab.
2. **Host profile:** **5070** or **spark**.
3. **Prompt set:**
   - **smoke_one** — one prompt; use first to verify wiring.
   - **midterm** — standard three-style set for presentations.
   - **capstone_triplet** — longer Phase 1 set when assigned.
4. Check the **Candidates** boxes:
   - **5070:** **wan21**, **wan22**
   - **spark:** **ltx23**, **hunyuan**, **wan22_14b**
5. Click **Run comparison**.
6. Wait until the status area says the job finished (Spark runs can take hours — use **tmux** on the server and do not close the tab).
7. Click **Refresh results** to fill the table (wall time, VRAM, clip length, resolution).
8. Click **Export Phase 1 CSV** and save the file for slides and reports.

**Midterm-style counts (for planning):**

- **5070 + midterm + wan21 & wan22** → 6 clips.
- **spark + midterm + ltx23, hunyuan, wan22_14b** → 9 clips.

### C. Your own prompt list — **Compare** → **Prompt queue (This will be our main work path for the time being)**

1. Scroll to **Prompt queue (custom batch)** on the **Compare** tab.
2. Enter **one prompt per line**. (Be careful about newlines, every break/newline is a new prompt. If a prompt rolls onto the next line due to length, that is fine)
3. Set **Iterations per prompt** (how many takes; seeds count up from **Base seed**).
4. Select **Candidates** above (same checkboxes as **Run comparison**). (Use Wan or HunYuan for production, LTX for audio)
5. Click **Run prompt queue** and keep the tab open until done.

Each iteration is a **full new** Comfy job (not a refinement of the previous video).

### D. Score clips (after they finish)

1. Notify team members that a new clip is available to score, include the clip title and file path.
2. On **Compare**, in **Comparison results**, find the row for your clip.
3. Click **Score** on that row (fills in IDs on the rubric form).
4. Enter all **five** rubric dimensions and your **Reviewer name**.
5. Click **Save all scores**.

### E. Multi-scene story (optional) — **Film** tab

Requires Ollama. Flow: **Create project** → **Plan** → **Approve plan** → for each scene click **Generate** → **Evaluate** → **Accept** or **Retry**. Clips still come from Comfy via the workflows in `workflows/`.

### If something fails

| Problem | What to check |
|---------|----------------|
| Compare fails immediately | Comfy not running; wrong profile; workflow file missing or still a placeholder |
| Health shows events error | Events window not running; restart Events and Workbench after changing `.env` |
| No video file | Comfy **Run** works manually first; re-export **API Format**; check `output/video` |
| Empty VRAM column | Normal if `nvidia-smi` is not installed on that host |

For install details, VPN, and OneDrive sync, see [operations-guide.md](../runbooks/operations-guide.md) and [dgx-spark-phase1.md](../runbooks/dgx-spark-phase1.md).
