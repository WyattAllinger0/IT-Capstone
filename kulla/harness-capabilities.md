---
id: harness-capabilities
guid: c9e24307-a9fc-4888-99b2-4c83ef69328d
node_type: config
collection: DEVELOPER
installed_at: 2026-10-14T20:02:14.229210+00:00
---

# Harness Capabilities — Cursor + Film Workbench

## python-runtime {node:config_value}

available: true
tool: python3 / project .venv
operator_visible: not_applicable
verify_via: pytest in repo root
detected_at: 2026-10-14T20:02:14.229210+00:00
detected_via: install-time-auto-detect

## network-http {node:config_value}

available: true
tool: httpx
operator_visible: not_applicable
verify_via: GET /api/health on workbench :8787
detected_at: 2026-10-14T20:02:14.229210+00:00
detected_via: install-time-auto-detect

## session-spawn {node:config_value}

available: false
operator_visible: false
notes: Substrate-only install; no fleet/session-spawn MCP in this repo.
detected_at: 2026-10-14T20:02:14.229210+00:00
detected_via: operator-interview

## bash-execution {node:config_value}

available: true
tool: shell
detected_at: 2026-10-14T20:02:14.229210+00:00
detected_via: install-time-auto-detect

## structured-question {node:config_value}

available: true
tool: Cursor AskQuestion / chat
detected_at: 2026-10-14T20:02:14.229210+00:00
detected_via: install-time-auto-detect
