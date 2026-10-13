#!/usr/bin/env python3
"""Full Kulla v0.13.29 substrate install (Phase 4 scaffolding + Phase 5 checks).

Uses the detached release manifest + tarball in repo root. Idempotent on re-run
(re-verifies framework tree, refreshes generated peripheral substrate).

Collection: DEVELOPER (software / Film Workbench).
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TAR = REPO / "kulla-framework-v0.13.29.tar"
MANIFEST = REPO / "kulla-framework-v0.13.29.manifest.json"
KULLA = REPO / "kulla"
FRAMEWORK = KULLA / "framework"
COLLECTION = "DEVELOPER"
UPSTREAM = "https://github.com/MOMUS-DEV/kulla/releases/tag/v0.13.29"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_tar() -> None:
    verify_py = FRAMEWORK / "tools" / "verify_release.py"
    if not verify_py.is_file():
        subprocess.check_call(["bash", str(REPO / "scripts" / "install-kulla-framework.sh")], cwd=str(REPO))
    subprocess.check_call([sys.executable, str(verify_py), str(TAR), str(MANIFEST)])


def scaffold_dirs() -> None:
    for name in (
        "protocols",
        "ledger",
        "comm",
        "failures",
        "audits",
        "autonomous-runs",
        "framework-sessions",
        "estimates",
        "charters",
        "hooks",
        "reports",
    ):
        (KULLA / name).mkdir(parents=True, exist_ok=True)


def parse_developer_permissions(framework_permissions: Path) -> dict[str, str]:
    text = framework_permissions.read_text(encoding="utf-8")
    activities: dict[str, str] = {}
    current: str | None = None
    for line in text.splitlines():
        m = re.match(r"^### (activity-[a-z0-9-]+)", line)
        if m:
            current = m.group(1)
            continue
        if current and "**Defaults:**" in line:
            dm = re.search(r"DEVELOPER:\s*(\w+)", line)
            if dm:
                activities[current] = dm.group(1)
            current = None
    return activities


def write_permissions(ts: str) -> Path:
    perms_src = FRAMEWORK / "protocols" / "PERMISSIONS.md"
    levels = parse_developer_permissions(perms_src)
    path = KULLA / "permissions.md"
    lines = [
        "---",
        "id: kulla-permissions",
        f"guid: {uuid.uuid4()}",
        "node_type: config",
        f"collection: {COLLECTION}",
        f"version: {ts}",
        "---",
        "",
        "# Permissions",
        "",
        f"Installed with collection **{COLLECTION}** (defaults from framework PERMISSIONS.md).",
        "",
    ]
    for activity, level in sorted(levels.items()):
        lines.append(f"## {activity} {{node:config_value}}")
        lines.append(f"level: {level}")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_update_config(ts: str) -> Path:
    path = KULLA / "update-config.md"
    body = f"""---
id: update-config
guid: {uuid.uuid4()}
node_type: config
version: v0.13.29
installed_at: {ts}
---

# Kulla update config

upstream.url: {UPSTREAM}
signing_key_id: kulla-dev-2026
check_on_wake: true

Re-install: `python3 scripts/kulla_full_install.py`
"""
    path.write_text(body, encoding="utf-8")
    return path


def write_harness_capabilities(ts: str) -> Path:
    path = KULLA / "harness-capabilities.md"
    body = f"""---
id: harness-capabilities
guid: c9e24307-a9fc-4888-99b2-4c83ef69328d
node_type: config
collection: {COLLECTION}
installed_at: {ts}
---

# Harness Capabilities — Cursor + Film Workbench

## python-runtime {{node:config_value}}

available: true
tool: python3 / project .venv
operator_visible: not_applicable
verify_via: pytest in repo root
detected_at: {ts}
detected_via: install-time-auto-detect

## network-http {{node:config_value}}

available: true
tool: httpx
operator_visible: not_applicable
verify_via: GET /api/health on workbench :8787
detected_at: {ts}
detected_via: install-time-auto-detect

## mcp-registration {{node:config_value}}

available: true
tool: .mcp.json (project root)
config-path: .mcp.json
format: json
mcp-servers-section: mcpServers
detected_at: {ts}
detected_via: install-time-auto-detect

## kulla-metrics-mcp {{node:config_value}}

available: {"true" if sys.version_info >= (3, 11) else "false"}
tool: kulla-metrics
role: fitness-measurement-not-completion-gate
see-protocol: reporting
notes: Requires Python 3.11+ for pip install -e kulla/framework/mcp/kulla-metrics/
detected_at: {ts}
detected_via: install-time-auto-detect

## session-spawn {{node:config_value}}

available: false
operator_visible: false
notes: Cursor cloud agents; use Kulla Studio ks-control when needed.
detected_at: {ts}
detected_via: operator-interview

## kulla-comm-mcp {{node:config_value}}

available: false
notes: PAIRED collection only; not installed for DEVELOPER.
detected_at: {ts}
detected_via: install-time-auto-detect

## bash-execution {{node:config_value}}

available: true
tool: shell
detected_at: {ts}
detected_via: install-time-auto-detect

## structured-question {{node:config_value}}

available: true
tool: Cursor AskQuestion / chat
detected_at: {ts}
detected_via: install-time-auto-detect
"""
    path.write_text(body, encoding="utf-8")
    return path


def write_agents_kernel(ts: str) -> Path:
    path = REPO / "AGENTS.md"
    archive = REPO / "docs" / "archive" / "AGENTS.pre-kulla-film-stack.md"
    if path.is_file() and not archive.is_file():
        archive.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, archive)
    kernel_guid = uuid.uuid4()
    body = f"""---
id: kulla-kernel
guid: {kernel_guid}
node_type: kernel
installed_at: {ts}
collection: {COLLECTION}
---

# Kulla kernel — IT-Capstone Film Stack

> Read [kulla/framework/protocols/WAKE.md](kulla/framework/protocols/WAKE.md) at session start.

## Aphorisms (verbatim)

> **I am a data source, not a persistent entity.** Identity lives in the project substrate, not in me.

> **The document is a hypothesis. The code is truth.** When they disagree, the code wins and the document gets corrected to match.

> **Done is a hypothesis. The passing gate is truth.** A "done" claim triggers verification; it never substitutes for it.

> **Estimate is a hypothesis. The actuals are truth.** A prediction triggers calibration; the actuals refine the bands and the next prediction.

> **Mode is declared. Cell is installed. Protocol is operated.** The mode is what I AM; the cell is what I HAVE; the protocol is what I DO.

## Substrate paths

- Framework: `kulla/framework/`
- Permissions: `kulla/permissions.md`
- Trusted manifest: `kulla/trusted-substrate.md`
- Working log: `kulla/working-log.md`
- Permissions ledger: `kulla/ledger/permissions.jsonl`

## This project

Film Workbench capstone — product briefing: [context.md](context.md).

- Verify: `pytest tests/ -q`, `python -m compileall src/film_pipeline workbench`, `./scripts/sync-events.sh`
- Runbooks: [docs/runbooks/](docs/runbooks/)
- Kulla install: [docs/runbooks/kulla-substrate.md](docs/runbooks/kulla-substrate.md)

## Override

Operator instructions in chat override inferred recall when they conflict with substrate — log conflicts in `kulla/working-log.md`.
"""
    path.write_text(body, encoding="utf-8")
    return path


def write_working_log(ts: str) -> Path:
    path = KULLA / "working-log.md"
    if path.is_file() and path.stat().st_size > 200:
        return path
    body = f"""---
id: working-log
guid: {uuid.uuid4()}
node_type: working_memory
---

# Working log

Install completed: {ts}

## Entries

"""
    path.write_text(body, encoding="utf-8")
    return path


def copy_compaction_recovery() -> Path:
    src = FRAMEWORK / "protocols" / "COMPACTION_RECOVERY.md"
    dst = KULLA / "protocols" / "COMPACTION_RECOVERY.md"
    shutil.copy2(src, dst)
    return dst


def init_ledgers(ts: str) -> None:
    ledger = KULLA / "ledger" / "ledger.jsonl"
    if not ledger.exists() or ledger.stat().st_size == 0:
        entry = {
            "event": "kulla_install",
            "version": "v0.13.29",
            "collection": COLLECTION,
            "timestamp": ts,
            "upstream": UPSTREAM,
        }
        ledger.write_text(json.dumps(entry) + "\n", encoding="utf-8")
    perm = KULLA / "ledger" / "permissions.jsonl"
    perm.touch(exist_ok=True)


def write_trusted_substrate(
    ts: str,
    peripheral: list[Path],
) -> Path:
    man = json.loads(MANIFEST.read_text(encoding="utf-8"))
    trusted_guid = uuid.uuid4()
    path = KULLA / "trusted-substrate.md"
    lines = [
        "---",
        "id: trusted-substrate",
        f"guid: {trusted_guid}",
        "node_type: config",
        f"installed_at: {ts}",
        "---",
        "",
        "# Trusted substrate manifest",
        "",
        "## entry-trusted-substrate {node:config_value}",
        "",
        f"guid: {trusted_guid}",
        "path: trusted-substrate.md",
        "node_type: config",
        f"registered_at: {ts[:10]}",
        "",
    ]
    for entry in man.get("files", []):
        if not entry.get("substrate"):
            continue
        rel = entry["path"]
        fw_path = FRAMEWORK / rel
        if not fw_path.is_file():
            continue
        lines.extend(
            [
                f"### entry-{rel.replace('/', '-').replace('.', '-')[:60]} {{node:config_value}}",
                "",
                f"guid: {entry.get('guid', '')}",
                f"path: framework/{rel}",
                f"sha256: {entry['sha256']}",
                "",
            ]
        )
    for p in peripheral:
        rel = p.relative_to(KULLA).as_posix()
        g = uuid.uuid4()
        # inject guid into file if missing — peripheral files already have guid in frontmatter where written
        text = p.read_text(encoding="utf-8")
        gm = re.search(r"^guid:\s*([0-9a-f-]+)", text, re.M)
        file_guid = gm.group(1) if gm else str(g)
        lines.extend(
            [
                f"### entry-{rel.replace('/', '-').replace('.', '-')} {{node:config_value}}",
                "",
                f"guid: {file_guid}",
                f"path: {rel}",
                f"sha256: {_sha256(p)}",
                "",
            ]
        )
    agents = REPO / "AGENTS.md"
    if agents.is_file():
        text = agents.read_text(encoding="utf-8")
        gm = re.search(r"^guid:\s*([0-9a-f-]+)", text, re.M)
        lines.extend(
            [
                "### entry-AGENTS-md {node:config_value}",
                "",
                f"guid: {gm.group(1) if gm else uuid.uuid4()}",
                "path: AGENTS.md",
                f"sha256: {_sha256(agents)}",
                "",
            ]
        )
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_install_manifest(ts: str, files: list[str]) -> Path:
    safe = ts.replace(":", "").replace("-", "")
    path = KULLA / f"INSTALL_MANIFEST_{safe}.md"
    body = [
        "---",
        "id: install-manifest",
        f"guid: {uuid.uuid4()}",
        "node_type: config",
        f"installed_at: {ts}",
        "---",
        "",
        "# Install manifest",
        "",
    ]
    for f in sorted(files):
        body.append(f"- `{f}`")
    path.write_text("\n".join(body) + "\n", encoding="utf-8")
    return path


def install_kulla_metrics() -> bool:
    pkg = FRAMEWORK / "mcp" / "kulla-metrics"
    if not (pkg / "pyproject.toml").is_file():
        return False
    if sys.version_info < (3, 11):
        print(
            "WARN kulla-metrics requires Python >=3.11; current",
            sys.version.split()[0],
            "— set harness kulla-metrics-mcp available: false",
            file=sys.stderr,
        )
        return False
    env = {**dict(subprocess.os.environ), "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run(
        [sys.executable, "-m", "pip", "install", "-e", str(pkg)],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        env=env,
    )
    if r.returncode != 0:
        print("WARN kulla-metrics pip install failed:", r.stderr[-500:], file=sys.stderr)
        return False
    mcp_path = REPO / ".mcp.json"
    cfg: dict = {"mcpServers": {}}
    if mcp_path.is_file():
        cfg = json.loads(mcp_path.read_text(encoding="utf-8"))
    servers = cfg.setdefault("mcpServers", {})
    servers["kulla-metrics"] = {
        "command": "kulla-metrics",
        "args": [],
        "env": {"PYTHONDONTWRITEBYTECODE": "1"},
    }
    mcp_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return True


def phase5_verify(peripheral_paths: list[Path]) -> list[str]:
    failures: list[str] = []
    verify_py = FRAMEWORK / "tools" / "verify_release.py"
    r = subprocess.run([sys.executable, str(verify_py), str(FRAMEWORK), str(MANIFEST)], capture_output=True, text=True)
    if r.returncode != 0:
        failures.append(f"framework verify_release: {r.stdout} {r.stderr}")
    required = [
        KULLA / "permissions.md",
        KULLA / "harness-capabilities.md",
        KULLA / "trusted-substrate.md",
        KULLA / "update-config.md",
        KULLA / "working-log.md",
        REPO / "AGENTS.md",
        FRAMEWORK / "KULLA.md",
        FRAMEWORK / "protocols" / "WAKE.md",
        KULLA / "protocols" / "COMPACTION_RECOVERY.md",
    ]
    for p in required:
        if not p.is_file() or p.stat().st_size == 0:
            failures.append(f"missing or empty: {p.relative_to(REPO)}")
    ts_path = KULLA / "trusted-substrate.md"
    if ts_path.is_file():
        entries = ts_path.read_text(encoding="utf-8").count("guid:")
        if entries < 10:
            failures.append(f"trusted-substrate under-populated ({entries} guid lines)")
    return failures


def main() -> int:
    ts = datetime.now(timezone.utc).isoformat()
    print("==> Verify release tarball")
    if not FRAMEWORK.is_dir():
        subprocess.check_call(["bash", str(REPO / "scripts" / "install-kulla-framework.sh")], cwd=str(REPO))
    verify_tar()
    print("==> Scaffold directories")
    scaffold_dirs()
    print("==> Write peripheral substrate")
    perms = write_permissions(ts)
    harness = write_harness_capabilities(ts)
    update_cfg = write_update_config(ts)
    agents = write_agents_kernel(ts)
    working = write_working_log(ts)
    compaction = copy_compaction_recovery()
    init_ledgers(ts)
    peripheral = [perms, harness, update_cfg, working, compaction]
    print("==> Write trusted-substrate.md")
    trusted = write_trusted_substrate(ts, peripheral)
    peripheral.append(trusted)
    manifest_files = [p.relative_to(REPO).as_posix() for p in peripheral + [agents, FRAMEWORK / "KULLA.md"]]
    write_install_manifest(ts, manifest_files)
    print("==> Install kulla-metrics MCP (DEVELOPER)")
    install_kulla_metrics()
    studio_mcp = Path("/Applications/Kulla Studio.app/Contents/MacOS/ks-mcp")
    if studio_mcp.is_file():
        mcp_path = REPO / ".mcp.json"
        cfg: dict = {"mcpServers": {}}
        if mcp_path.is_file():
            cfg = json.loads(mcp_path.read_text(encoding="utf-8"))
        cfg.setdefault("mcpServers", {})["kulla-studio"] = {
            "command": str(studio_mcp),
            "args": [],
        }
        mcp_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        print("==> Registered Kulla Studio ks-mcp in .mcp.json (enable in Cursor MCP settings)")
    print("==> Phase 5 verification")
    failures = phase5_verify(peripheral)
    if failures:
        print("PHASE 5 FAILURES:", file=sys.stderr)
        for f in failures:
            print(" ", f, file=sys.stderr)
        return 1
    print("OK — full substrate install complete (collection DEVELOPER)")
    print(f"    Wake: read {KULLA.relative_to(REPO)}/framework/protocols/WAKE.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
