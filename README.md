# IT-Capstone Film Stack

Team 8 capstone: self-hosted Wan video + **Film Workbench** for profile/tier selection and team usage tracking.

## Film Workbench (Phase 1)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
export PYTHONPATH=src REPO_ROOT=.

# Terminal 1 — Events API (or: ./scripts/run-events.sh)
uvicorn film_pipeline.events_server:app --host 127.0.0.1 --port 8788

# Terminal 2 — Workbench UI (or: ./scripts/run-workbench.sh)
uvicorn workbench.app:app --host 127.0.0.1 --port 8787
```

Open http://127.0.0.1:8787 — see [docs/runbooks/workbench-local.md](docs/runbooks/workbench-local.md) for ComfyUI, model downloads, and manual acceptance.

**Phase 1 comparison (5070 + Spark):** [docs/runbooks/phase1-5070-operator.md](docs/runbooks/phase1-5070-operator.md) · [model-comparison.md](docs/runbooks/model-comparison.md)

**Build ticket:** [docs/tickets/BUILD-workbench-phase1.md](docs/tickets/BUILD-workbench-phase1.md)

## Verify

```bash
pytest tests/ -q
python -m compileall src/film_pipeline workbench
./scripts/sync-events.sh
```

Kulla kernel: [AGENTS.md](AGENTS.md) · Product briefing: [context.md](context.md) · Substrate: [docs/runbooks/kulla-substrate.md](docs/runbooks/kulla-substrate.md)
