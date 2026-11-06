# Midterm slide — System Architecture

**Figure 1 caption (suggested):** Dual-GPU film stack: two **local** Workbench + ComfyUI stacks today (5070 consumer POC, Spark production leg); SSH remote access planned.

## Diagram (Mermaid — paste into [mermaid.live](https://mermaid.live) and export PNG/SVG)

See `midterm-system-architecture.mmd` and **`midterm-system-architecture.png`** in this folder.

## Components (right-hand slide bullets)

Copy each line into the slide; trim if space is tight.

| Component | Role (slide text) |
|-----------|-------------------|
| **Film Workbench / ComfyUI** | Workbench UI and API drive batched **Compare** runs, smoke tests, and rubric scoring; ComfyUI executes exported workflow JSON and writes MP4s to `output/video`. |
| **Video models** | **5070:** Wan 2.1 T2V 1.3B + Wan 2.2 TI2V 5B @ 832×480 (midterm frozen). **Spark:** LTX-Video 2.3, Hunyuan Video, Wan 2.2 T2V **14B** @ 1280×720 production spec. |
| **Agent (VLM) roles** | **Planner** (Ollama) turns an idea + story bible into scene JSON; **Evaluator** (VLM) scores clips vs. scene brief. Optional — Compare path does not require LLM. |
| **Story bible** | Shared creative constraints (logline, tone, visual style, characters) injected into planner prompts; stored per film project under `data/film-projects/`. |
| **Event store** | Per-host **SQLite** (`data/events.db`) via Events API `:8788` on each machine today — records `model_comparison`, `video_gen`, `llm_call`, rubric scores; offline spool sync via `sync-events.sh`. |
| **Usage logs** | Workbench **Usage** tab reads the local event store for wall/GPU time, VRAM, candidate id, prompt set, outcome — feeds Phase 1 CSV export (merge 5070 + Spark CSVs for slides). |
| **Key tools** | Python/FastAPI, ComfyUI, Hugging Face weights, Ollama, `nvidia-smi`, ffmpeg (optional), OneDrive (clip handoff); **planned:** MU VPN + SSH port forward to Spark. |

## One-line architecture summary (speaker note)

Today each GPU host runs a **local** loop (browser → Workbench → ComfyUI → MP4 + events on that box); midterm metrics come from merging exports from **5070** and **Spark**; remote Workbench via SSH is planned, not live yet.
