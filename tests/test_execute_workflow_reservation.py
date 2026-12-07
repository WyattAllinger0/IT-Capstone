from __future__ import annotations

from film_pipeline import comfy_client, comfy_pool


def test_execute_workflow_aborts_only_when_queue_fails(monkeypatch) -> None:
    comfy_pool._pending_assignments.clear()
    base = "http://127.0.0.1:8191"
    comfy_pool._pending_assignments[base] = 1

    def fail_queue(*_a, **_k):
        raise RuntimeError("queue failed")

    monkeypatch.setattr(comfy_client, "queue_prompt", fail_queue)

    try:
        comfy_client.execute_workflow({}, "prompt", comfy_url=base, timeout_s=1.0)
    except RuntimeError:
        pass
    assert not comfy_pool._pending_assignments


def test_execute_workflow_keeps_reservation_cleared_after_queue(monkeypatch) -> None:
    comfy_pool._pending_assignments.clear()
    base = "http://127.0.0.1:8192"
    comfy_pool._pending_assignments[base] = 1

    monkeypatch.setattr(
        comfy_client,
        "queue_prompt",
        lambda *_a, **_k: {"prompt_id": "p1"},
    )

    def fail_wait(*_a, **_k):
        raise TimeoutError("wait failed")

    monkeypatch.setattr(comfy_client, "wait_for_history", fail_wait)

    try:
        comfy_client.execute_workflow({}, "prompt", comfy_url=base, timeout_s=1.0)
    except TimeoutError:
        pass
    assert not comfy_pool._pending_assignments