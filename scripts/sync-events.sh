#!/usr/bin/env bash
# Drain pending spool files to the central Events API. Exit 1 if any remain.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [[ -d .venv ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
export REPO_ROOT="$ROOT"

python - <<'PY'
from film_pipeline.ledger import sync_pending

synced, remaining = sync_pending()
print(f"synced={synced} remaining_pending={remaining}")
raise SystemExit(1 if remaining else 0)
PY
