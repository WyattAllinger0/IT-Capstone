---
id: harness-capabilities
guid: c9e24307-a9fc-4888-99b2-4c83ef69328d
node_type: config
collection: DEVELOPER
installed_at: 2026-10-06T20:53:43.491447+00:00
---

# Harness Capabilities — Cursor + Film Workbench

## python-runtime {node:config_value}

available: true
tool: python3 / project .venv
operator_visible: not_applicable
verify_via: pytest in repo root
detected_at: 2026-10-06T20:53:43.491447+00:00
detected_via: install-time-auto-detect

## network-http {node:config_value}

available: true
tool: httpx
operator_visible: not_applicable
verify_via: GET /api/health on workbench :8787
detected_at: 2026-10-06T20:53:43.491447+00:00
detected_via: install-time-auto-detect

## mcp-registration {node:config_value}

available: true
tool: .mcp.json (project root)
config-path: .mcp.json
format: json
mcp-servers-section: mcpServers
detected_at: 2026-10-06T20:53:43.491447+00:00
detected_via: install-time-auto-detect

## kulla-metrics-mcp {node:config_value}

available: false
tool: kulla-metrics
role: fitness-measurement-not-completion-gate
see-protocol: reporting
notes: Requires Python 3.11+ for pip install -e kulla/framework/mcp/kulla-metrics/
detected_at: 2026-10-06T20:53:43.491447+00:00
detected_via: install-time-auto-detect

## session-spawn {node:config_value}

available: false
operator_visible: false
notes: Cursor cloud agents; use Kulla Studio ks-control when needed.
detected_at: 2026-10-06T20:53:43.491447+00:00
detected_via: operator-interview

## kulla-comm-mcp {node:config_value}

available: false
notes: PAIRED collection only; not installed for DEVELOPER.
detected_at: 2026-10-06T20:53:43.491447+00:00
detected_via: install-time-auto-detect

## bash-execution {node:config_value}

available: true
tool: shell
detected_at: 2026-10-06T20:53:43.491447+00:00
detected_via: install-time-auto-detect

## structured-question {node:config_value}

available: true
tool: Cursor AskQuestion / chat
detected_at: 2026-10-06T20:53:43.491447+00:00
detected_via: install-time-auto-detect
