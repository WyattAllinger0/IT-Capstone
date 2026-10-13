#!/usr/bin/env bash
# Install Kulla v0.13.29 framework substrate from the release tarball + detached manifest.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

TAR="${KULLA_RELEASE_TAR:-$REPO_ROOT/kulla-framework-v0.13.29.tar}"
MANIFEST="${KULLA_RELEASE_MANIFEST:-$REPO_ROOT/kulla-framework-v0.13.29.manifest.json}"

if [[ ! -f "$TAR" ]]; then
  echo "Missing release tarball: $TAR" >&2
  exit 1
fi
if [[ ! -f "$MANIFEST" ]]; then
  echo "Missing detached manifest: $MANIFEST" >&2
  exit 1
fi

echo "==> Verify tarball (gate 2)"
python3 - "$TAR" "$MANIFEST" <<'PY'
import sys
import tarfile
from pathlib import Path

tar_path, manifest_path = sys.argv[1], sys.argv[2]
# Extract verify_release from tarball without full install
with tarfile.open(tar_path, "r:*") as tf:
    member = tf.getmember("framework/tools/verify_release.py")
    verify_src = tf.extractfile(member).read()
verify_path = Path("/tmp/kulla_verify_release.py")
verify_path.write_bytes(verify_src)
PY
python3 /tmp/kulla_verify_release.py "$TAR" "$MANIFEST"

FRAMEWORK_DIR="$REPO_ROOT/kulla/framework"
if [[ -d "$FRAMEWORK_DIR" && -n "$(ls -A "$FRAMEWORK_DIR" 2>/dev/null || true)" ]]; then
  echo "==> Removing existing $FRAMEWORK_DIR"
  rm -rf "$FRAMEWORK_DIR"
fi

echo "==> Extract framework/ -> kulla/framework/"
mkdir -p "$REPO_ROOT/kulla"
python3 - "$TAR" "$REPO_ROOT/kulla" <<'PY'
import sys
import tarfile
from pathlib import Path

tar_path, kulla_root = sys.argv[1], Path(sys.argv[2])
dest = kulla_root / "framework"
dest.mkdir(parents=True, exist_ok=True)
with tarfile.open(tar_path, "r:*") as tf:
    for m in tf.getmembers():
        if not m.isfile() or not m.name.startswith("framework/"):
            continue
        rel = m.name[len("framework/") :]
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        with tf.extractfile(m) as src, open(out, "wb") as dst:
            dst.write(src.read())
PY

echo "==> Verify installed tree (Phase 4 Step 2)"
python3 "$FRAMEWORK_DIR/tools/verify_release.py" "$FRAMEWORK_DIR" "$MANIFEST"

echo "==> Scaffold peripheral directories"
for d in protocols ledger comm failures audits; do
  mkdir -p "$REPO_ROOT/kulla/$d"
  touch "$REPO_ROOT/kulla/$d/.gitkeep"
done

HARNESS="$REPO_ROOT/kulla/harness-capabilities.md"
if [[ ! -f "$HARNESS" ]]; then
  echo "==> Write kulla/harness-capabilities.md (Cursor / Film Workbench)"
  cat > "$HARNESS" <<'EOF'
---
id: harness-capabilities
guid: c9e24307-a9fc-4888-99b2-4c83ef69328d
cluster: agent-protocols
node_type: config
---

# Harness Capabilities — IT-Capstone Film Workbench

Installed for Cursor + local Python workbench. Refresh via `scripts/install-kulla-framework.sh`.

## python-runtime {node:config_value}

available: true
tool: (system python3 / project .venv)
operator_visible: not_applicable
verify_via: pytest in repo root
detected_at: install-time
detected_via: install-time-auto-detect

## network-http {node:config_value}

available: true
tool: httpx (ComfyUI, Ollama, Events API)
operator_visible: not_applicable
verify_via: GET /api/health on workbench
detected_at: install-time
detected_via: install-time-auto-detect

## kulla-mcp {node:config_value}

available: partial
tool: user-kulla MCP (Kulla Studio control plane when running)
operator_visible: true
verify_via: kulla_pull_context / setup_session in Cursor
notes: Workbench logs planner sessions to kulla/ledger/ when KULLA_ENABLED=true.
detected_at: install-time
detected_via: operator-interview
EOF
fi

UPDATE_CFG="$REPO_ROOT/kulla/update-config.md"
if [[ ! -f "$UPDATE_CFG" ]]; then
  echo "==> Write kulla/update-config.md"
  cat > "$UPDATE_CFG" <<EOF
---
id: update-config
version: v0.13.29
upstream: https://github.com/MOMUS-DEV/kulla/releases/tag/v0.13.29
signing_key_id: kulla-dev-2026
installed_at: $(date -u +"%Y-%m-%dT%H:%M:%SZ")
---

# Kulla update config

Re-install from local tarball:

\`\`\`bash
./scripts/install-kulla-framework.sh
\`\`\`

Release artifacts in repo: \`kulla-framework-v0.13.29.tar\`, \`kulla-framework-v0.13.29.manifest.json\`.
EOF
fi

echo "==> Done. Set KULLA_ENABLED=true in .env and register this repo in Kulla Studio (see docs/runbooks/kulla-substrate.md)."
