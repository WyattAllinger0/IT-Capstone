# Operator manual checklist — BUILD-workbench-phase1

Complete after automated tests pass. Record date and machine in `.cursor/agent-memory/session-handoff.md`.

## Environment

- [ ] `.env` created from `.env.example`
- [ ] `EVENTS_API_KEY` set (same on Events server and Workbench)
- [ ] Events API running (`:8788`)
- [ ] Workbench running (`:8787`)

## ComfyUI + models

- [ ] ComfyUI reachable at `COMFYUI_URL`
- [ ] Preview weights downloaded (~18 GB)
- [ ] `workflows/wan22/ti2v_5b_smoke.json` replaced with ComfyUI API export
- [ ] One test clip generated inside ComfyUI UI

## Ollama

- [ ] `ollama pull qwen2.5:7b` (or chosen model)
- [ ] `OLLAMA_URL` reachable

## Acceptance

- [ ] **J-P0-WB-001** Smoke from UI → event in central store
- [ ] **J-P0-WB-002** Stop Events API, generate, restart, `./scripts/sync-events.sh` → single event
- [ ] **J-P0-WB-003** Plan + clip with `KULLA_ENABLED=false` → token fields in store
- [ ] Profile switch changes tier dropdown
