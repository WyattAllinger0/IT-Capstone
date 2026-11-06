from __future__ import annotations

import threading

from film_pipeline.memory_admission import AdmissionConfig, MemoryAdmissionGate


def test_admits_three_jobs_with_slush() -> None:
    gate = MemoryAdmissionGate(
        AdmissionConfig(memory_budget_gb=128, memory_slush_gb=20, max_pool_util=1.0)
    )
    # cap = (128 - 20) * 1.0 = 108; 3×35 = 105 fits
    tokens = [gate.try_acquire(35.0) for _ in range(3)]
    assert all(tokens)
    assert gate.try_acquire(35.0) is None
    for t in tokens:
        if t:
            gate.release(t)
    assert gate.try_acquire(35.0) is not None


def test_acquire_waits_until_release() -> None:
    gate = MemoryAdmissionGate(
        AdmissionConfig(memory_budget_gb=100, memory_slush_gb=10, max_pool_util=1.0, poll_s=0.01),
        sleep=lambda _: None,
    )
    first = gate.try_acquire(90.0)
    assert first is not None
    done = threading.Event()
    acquired: list[str] = []

    def waiter() -> None:
        acquired.append(gate.acquire(5.0, timeout_s=2.0))
        done.set()

    thread = threading.Thread(target=waiter)
    thread.start()
    thread.join(timeout=0.5)
    assert not done.is_set()
    gate.release(first)
    thread.join(timeout=2.0)
    assert done.is_set()
    assert len(acquired) == 1


def test_spark_catalog_35gb_three_fit() -> None:
    from film_pipeline.profiles import job_vram_estimate_gb

    gate = MemoryAdmissionGate(
        AdmissionConfig(memory_budget_gb=128, memory_slush_gb=20, max_pool_util=1.0)
    )
    est = job_vram_estimate_gb("spark", "wan22_14b")
    assert est == 35.0
    tokens = [gate.try_acquire(est) for _ in range(3)]
    assert all(tokens)
    assert gate.try_acquire(est) is None


def test_catalog_40gb_only_two_fit() -> None:
    gate = MemoryAdmissionGate(
        AdmissionConfig(memory_budget_gb=128, memory_slush_gb=20, max_pool_util=1.0)
    )
    assert gate.try_acquire(40.0) is not None
    assert gate.try_acquire(40.0) is not None
    assert gate.try_acquire(40.0) is None
