# QA registry — IT-Capstone Film Stack

> **Owner:** QA team. Feature builders read only.

## Staleness config

- process_flows_max_age_days: 21

## P0 journeys (workbench)

- id: J-P0-WB-001 | name: Workbench smoke generate + central event | roles: operator | automated: partial (API tests) | tests: tests/test_events_dedup.py, manual UI | sunny: ComfyUI up, workflow exported | rainy: missing workflow file → 400
- id: J-P0-WB-002 | name: Spool sync without duplicate events | roles: operator | automated: tests/test_spool_ack.py | tests: sync-events.sh | sunny: API returns 201 then 200 duplicate on retry | rainy: pending spool until sync
- id: J-P0-WB-003 | name: Agent generate with Kulla off | roles: operator | automated: manual | tests: — | sunny: Ollama returns plan + ComfyUI clip + llm_call event | rainy: Ollama down → 502
- id: J-P0-WB-004 | name: Model comparison batch (Compare tab) | roles: operator | automated: partial (pytest mocks Comfy; no GPU in CI) | tests: tests/test_comparison.py, manual Compare + Usage | sunny: Comfy up, prompts/candidates configured → model_comparison events with timing | rainy: invalid candidate → 400; Comfy down → 502; results fetch when events store down → 502

## P1 journeys

_(none yet)_

## Coverage policy

- integration_smoke: Workbench health + events dedup via pytest
- manual_only: ComfyUI clip quality, full Wan workflow export

## QA history

- last_qa_pass: — | verdict: — | branch: —
