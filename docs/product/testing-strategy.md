# Testing strategy — Film Workbench Phase 1

## Automated (CI / `/check`)

```bash
pytest tests/ -q
python -m compileall src/film_pipeline workbench
./scripts/sync-events.sh   # expects empty spool or reachable Events API
```

| Area | Tests |
|------|--------|
| Events dedup | `tests/test_events_dedup.py` |
| Spool ACK | `tests/test_spool_ack.py` |
| Profile tier filter | `tests/test_profiles_models.py` |
| Workbench health | `tests/test_health.py` |

## Manual (operator)

Complete checklist in [BUILD-workbench-phase1](../tickets/BUILD-workbench-phase1.md) section C2 after ComfyUI + models are configured.

## Out of scope Phase 1

- Playwright UI automation
- ComfyUI integration tests in CI (requires GPU + weights)
