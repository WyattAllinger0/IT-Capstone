# Film Workbench — user guide

Step-by-step instructions for starting the stack, preparing ComfyUI workflows, and generating clips from the Workbench. No coding required for day-to-day use.

**Main day-to-day work:** open the **Chain** tab on Spark to build long clips from short segments, fix individual shots, score them, and stitch `master.mp4`.

**Technical runbooks (install, VPN, SSH, parallel Comfy):** [operations-guide.md](../runbooks/operations-guide.md) · [DGX Spark Phase 1](../runbooks/dgx-spark-phase1.md) · [Wan chain workflow workbook](../runbooks/wan22-chain-workflow-workbook.md)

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
| Wan 2.2 14B I2V (Chain, segments 2+) | `workflows/wan22/i2v_14b_chain.json` or `i2v_14b_fmlf_chain.json` (see chain workbook) |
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

Workbench **Compare** runs name files like `wan22_midterm_0.mp4` under Comfy `output/video/`. **Chain** projects live under `data/film-projects/<project_id>/` on the Spark (segment MP4s + `master.mp4`). Finished Compare clips are copied to the team OneDrive folder `IT Capstone/team-output/video/` on the Spark via `scripts/watch-clips-to-onedrive.sh` (chain project folders are not synced by that script).

---

## 3. Chain tab — long-form clips (main workflow)

Use this tab on the **DGX Spark** to turn a story prompt into a full-length video built from many short **shots** (segments). Each shot is about **4 seconds**; you choose a **target** length (for example **60 seconds** → **15 shots**).

Open **http://127.0.0.1:8787** → click **Chain** in the top navigation (after **Compare**).

### What Chain mode does (plain language)

| Mode | When to use it | What happens |
|------|----------------|----------------|
| **Chain** | Final production; shots must connect smoothly | **Shot 1** is made from text only (T2V). **Shot 2+** use image-to-video (I2V) conditioned on the **last ~1 second (24 frames)** of the previous shot so motion continues. When **every** shot succeeds, the Workbench stitches **`master.mp4`**. |
| **Concurrent** | Faster first drafts; continuity between shots is not automatic | Every shot is generated **at the same time** (as many parallel Comfy workers as the lab configured). Good for timing tests; use **Chain** when you care about shot-to-shot flow. |

**Important:** In **Concurrent** mode, **Start shot** and **Through shot** are ignored — the run always covers all shots for the target length. **Resume one shot** only works in **Chain** mode.

### Before you run

1. **Health** at the top of the page should show Comfy and the events store as OK.
2. **ComfyUI** must stay running on Spark the whole time (runs can take many hours).
3. **Leave the Chain browser tab open** until the status area at the bottom stops updating and the job finishes.
4. On Spark, use **Host profile** **spark** and candidate **wan22_14b** unless the team assigns another model.
5. Chain needs the **T2V** and **I2V** workflow exports on the Spark repo (see section 2 and the [chain workflow workbook](../runbooks/wan22-chain-workflow-workbook.md)).

### Fields on the Chain tab (top panel)

| Field | What to enter |
|-------|----------------|
| **Host profile** | **spark** on the DGX (independent of the Compare tab). |
| **Project** | **— New run —** for a brand-new story, or pick an existing project to continue or fix shots. |
| **New project id** | Optional short name (e.g. `pip-story`) when starting new; otherwise the system picks an id. |
| **Start shot #** | **Chain only.** First shot to (re)generate, counting from **1**. Use **1** for a full new run. |
| **Through shot #** | **Chain only.** Last shot to regenerate. **Leave blank** to run through the **last shot** of the project. Blank does **not** mean “only one shot.” |
| **Execution mode** | **Chain** (production) or **Concurrent** (parallel draft). |
| **Candidate** | Usually **Wan 2.2 T2V 14B** (`wan22_14b`). |
| **Base prompt** | Overall description of the video (required unless you fill per-segment prompts). |
| **Optional: one prompt per segment** | One line per shot; line 1 = shot 1, line 2 = shot 2, etc. Overrides **Base prompt** for those shots. |
| **Segment duration (s)** | Length of each shot in seconds (default **4**). |
| **Target duration (s)** | Total video length you want (default **60**). The Workbench divides this by segment length to get the shot count. |
| **Base seed** | Starting random seed (default **101**); later shots use related seeds automatically. |

Under **Start shot**, the **Reference** hint tells you whether the prior shot exists and is OK on disk — required when resuming shot 2 or later in **Chain** mode.

### Step-by-step: new long-form clip (Chain mode)

1. Open the **Chain** tab.
2. Set **Host profile** to **spark**.
3. Leave **Project** on **— New run —**. Optionally type a **New project id**.
4. Set **Execution mode** to **Chain**.
5. Leave **Start shot** at **1** and **Through shot** **blank**.
6. Choose **Candidate** **wan22_14b**.
7. Enter a **Base prompt** (and/or one line per shot in the optional box).
8. Confirm **Segment duration** and **Target duration** (e.g. 4 s × 60 s → 15 shots).
9. Click **Run segment batch**.
10. Watch **Segment status** — each row is a shot: **Ok** = yes/no, **Status** = Comfy state, **Error** if something failed, **Path** = where the MP4 lives on the server.
11. When the job completes, read the JSON in the status box at the bottom. If every shot is OK, find **`master.mp4`** in the project folder: `data/film-projects/<project_id>/` on the Spark.

**Planning math:** shot count ≈ **target duration ÷ segment duration** (e.g. 60 ÷ 4 = **15 shots**). Long runs are normal — use **tmux** on the Spark so SSH disconnect does not kill the Workbench.

### Step-by-step: fix one bad shot (Chain resume)

Use this when most shots are **Ok** but one middle shot needs a new prompt or failed.

1. **Project** → select the existing project (**Refresh projects** if you do not see it).
2. Set **Execution mode** to **Chain** (required).
3. Set **Start shot #** and **Through shot #** to the shot you want to redo (same number for a single shot). **Tip:** click that row in **Segment status** — the form fills Start and Through for you.
4. Check the **Reference** line: shot **N** needs shot **N−1** marked **Ok** with a file on disk.
5. Adjust the prompt (base or the matching line in per-segment prompts).
6. Click **Run segment batch** again.

Only shots in the **Start…Through** range are regenerated. Shots **after Through** stay as they were (the UI may show a **continuity** note if later shots were not re-linked to your new clip — expected when Through is not the last shot).

**After a partial fix:** if `master.mp4` did not rebuild automatically, open the **Merge** tab, choose **Load from chain project**, pick the project, **Load OK segments (in order)**, then **Merge clips** to build a combined file under `data/film-projects/merges/`.

### Step-by-step: concurrent draft (optional)

1. Same as a new run, but set **Execution mode** to **Concurrent**.
2. **Start shot** / **Through shot** gray out — ignore them.
3. **Run segment batch**. All shots queue in parallel (subject to GPU pool limits).
4. Review each shot in **Segment status**. Switch to **Chain** mode later if you need true shot-to-shot conditioning on a rerun.

### Where project files live

| Item | Location (on the Spark) |
|------|-------------------------|
| Project root | `data/film-projects/<project_id>/` |
| Each shot | `segments/000/`, `segments/001/`, … (numbered folders with MP4 + `comfy_history.json`) |
| Run summary | `manifest.json` (status per shot, stitch errors, prompts) |
| Full stitch | `master.mp4` in the project folder — **only if every shot succeeded** |

If any shot fails, **`master.mp4` is not updated**; read **Error** on that row and `stitch_error` in the manifest. Comfy’s short error text is also stored per segment.

### Production scoring (same Chain tab, scroll down)

Score each **ok** shot for capstone rubric (**condition = chain_production**).

1. Select the same **Project** (scores load with the project).
2. Read the five **rubric dimensions** listed above the table (1–5 scale).
3. Enter **Reviewer name** (your name).
4. For each **ok** shot row, fill all five score columns and optional **Notes**.
5. Click **Save all scores**.

**Pass rule for production:** every dimension must be **3 or higher** on a shot (nothing below 3).

**Spreadsheet workflow:**

1. **Download CSV template** → fill in Excel/Sheets → **Import CSV**.
2. Or **Export CSV** after scoring to share with the team.

Scores are stored in the same file Compare uses: `data/eval/rubric-scores.csv`. **Results** charts update after scores exist.

### Chain tab quick troubleshooting

| Problem | What to do |
|---------|------------|
| Job fails immediately | Comfy down; wrong profile; missing T2V/I2V workflow JSON on Spark |
| Shot 2+ fails on resume | Prior shot not **Ok** or MP4 missing — fix or regenerate shot N−1 first |
| No `master.mp4` | At least one shot not **Ok** — fix failed shots or use **Merge** for ok segments only |
| “Reference: … not ok” | Complete or rerun the previous shot before chaining |
| Resume ignored | Execution mode must be **Chain**, and **Project** must be an existing id (not New run) |
| Tab closed mid-run | Job may still run on the server; reopen Workbench, select **Project**, **Refresh projects**, check **Segment status** |

Detail for operators and parallel Comfy: [operations-guide.md](../runbooks/operations-guide.md#long-form-segments-chain-tab).

---

## 4. Other Workbench tabs (secondary)

Use these when Chain is not the goal.

### Before any run

- Confirm **Health** shows Comfy and events as OK.
- **Host profile** must match the machine: **5070** on the PC, **spark** on the DGX.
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

### B. Model comparison batch — **Compare** tab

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

### C. Short standalone clips — **Compare** → **Prompt queue**

1. Scroll to **Prompt queue (custom batch)** on the **Compare** tab.
2. Enter **one prompt per line**. (Be careful about newlines, every break/newline is a new prompt. If a prompt rolls onto the next line due to length, that is fine)
3. Set **Iterations per prompt** (how many takes; seeds count up from **Base seed**).
4. Select **Candidates** above (same checkboxes as **Run comparison**). (Wan or Hunyuan for picture; LTX when you need audio.)
5. Click **Run prompt queue** and keep the tab open until done.

Each iteration is a **full new** Comfy job (not a refinement of the previous video).

### D. Score clips (after they finish)

1. Notify team members that a new clip is available to score, include the clip title and file path.
2. On **Compare**, in **Comparison results**, find the row for your clip.
3. Click **Score** on that row (fills in IDs on the rubric form).
4. Enter all **five** rubric dimensions and your **Reviewer name**.
5. Click **Save all scores**.

### E. Manual splice — **Merge** tab

Concatenate MP4s that already exist on the Spark (paths under the repo, `data/film-projects/`, or Comfy output). **Load from chain project** → **Load OK segments (in order)** is the usual path after a partial Chain regen. Requires **ffmpeg** on the server.

### F. Multi-scene story (optional) — **Film** tab

Requires Ollama. Flow: **Create project** → **Plan** → **Approve plan** → per-scene **Generate** → **Evaluate** → **Accept** or **Retry**. Separate from Chain long-form projects.

### If something fails

| Problem | What to check |
|---------|----------------|
| Chain / Compare fails immediately | Comfy not running; wrong profile; workflow file missing or still a placeholder |
| Chain shot 2+ fails | Prior segment MP4 missing; I2V workflow not exported — see chain workbook |
| Health shows events error | Events window not running; restart Events and Workbench after changing `.env` |
| No video file | Comfy **Run** works manually first; re-export **API Format**; check `output/video` |
| Empty VRAM column | Normal if `nvidia-smi` is not installed on that host |

For install details, VPN, and OneDrive sync, see [operations-guide.md](../runbooks/operations-guide.md) and [dgx-spark-phase1.md](../runbooks/dgx-spark-phase1.md).
