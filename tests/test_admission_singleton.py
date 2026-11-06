from __future__ import annotations

from film_pipeline import comfy_pool


def test_admission_gate_singleton_per_profile() -> None:
    comfy_pool._admission_gates.clear()
    gate_a = comfy_pool.admission_gate_for_profile("spark")
    gate_b = comfy_pool.admission_gate_for_profile("spark")
    assert gate_a is gate_b
    token = gate_a.try_acquire(104.0)
    assert token is not None
    assert gate_b.try_acquire(5.0) is None
    gate_a.release(token)
