from __future__ import annotations

import threading
from typing import Literal

import httpx

from film_pipeline.memory_admission import AdmissionConfig, MemoryAdmissionGate
from film_pipeline.profiles import (
    comfy_instances_for_profile,
    job_vram_estimate_gb,
    resolve_admission_config,
    resolve_comparison_parallelism,
)
from film_pipeline.settings import get_settings

UrlStrategy = Literal["fixed", "least_busy"]

_url_locks: dict[str, threading.Lock] = {}
_url_locks_guard = threading.Lock()
_admission_gates: dict[str, MemoryAdmissionGate] = {}
_admission_gates_guard = threading.Lock()
_queue_depth_cache: dict[str, tuple[float, int]] = {}
_queue_depth_guard = threading.Lock()
_QUEUE_CACHE_TTL_S = 3.0


def url_lock(base_url: str) -> threading.Lock:
    key = base_url.rstrip("/")
    with _url_locks_guard:
        lock = _url_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _url_locks[key] = lock
        return lock


def _instances_for_candidate(profile_id: str, candidate_id: str):
    return [
        inst
        for inst in comfy_instances_for_profile(profile_id)
        if candidate_id in inst.candidates
    ]


def resolve_comfy_url(
    profile_id: str,
    candidate_id: str,
    *,
    strategy: UrlStrategy = "fixed",
) -> str:
    instances = _instances_for_candidate(profile_id, candidate_id)
    if not instances:
        return get_settings().comfyui_url.rstrip("/")
    if strategy == "fixed" or len(instances) == 1:
        return instances[0].url.rstrip("/")
    return _least_busy_url([i.url for i in instances])


def _queue_depth(base_url: str) -> int:
    import time

    from film_pipeline.comfy_client import fetch_queue_status

    key = base_url.rstrip("/")
    now = time.time()
    with _queue_depth_guard:
        cached = _queue_depth_cache.get(key)
        if cached is not None and now - cached[0] < _QUEUE_CACHE_TTL_S:
            return cached[1]
    try:
        status = fetch_queue_status(base_url=key)
        pending = len(status.get("queue_pending") or [])
        running = len(status.get("queue_running") or [])
        depth = pending + running
    except (httpx.HTTPError, OSError, ValueError):
        depth = 999
    with _queue_depth_guard:
        _queue_depth_cache[key] = (now, depth)
    return depth


def _least_busy_url(urls: list[str]) -> str:
    normalized = [u.rstrip("/") for u in urls]
    return min(normalized, key=_queue_depth)


def admission_gate_for_profile(profile_id: str) -> MemoryAdmissionGate | None:
    cfg = resolve_admission_config(profile_id)
    if cfg is None:
        return None
    with _admission_gates_guard:
        gate = _admission_gates.get(profile_id)
        if gate is None:
            gate = MemoryAdmissionGate(cfg)
            _admission_gates[profile_id] = gate
        return gate


def pool_reachable_for_candidates(profile_id: str, candidate_ids: list[str]) -> bool:
    for cid in candidate_ids:
        url = resolve_comfy_url(profile_id, cid, strategy="fixed")
        if not _ping_url(url):
            return False
    return True


def comfy_preflight_ok(profile_id: str, candidate_ids: list[str]) -> bool:
    """When a profile defines comfy_instances, every candidate endpoint must respond."""
    if comfy_instances_for_profile(profile_id):
        return pool_reachable_for_candidates(profile_id, candidate_ids)
    from film_pipeline import comfy_client

    return comfy_client.ping()


def _ping_url(base_url: str) -> bool:
    from film_pipeline import comfy_client

    return comfy_client.ping(base_url)


def comparison_worker_count(profile_id: str) -> int:
    return max(1, resolve_comparison_parallelism(profile_id))


def estimate_job_gb(profile_id: str, candidate_id: str) -> float:
    return job_vram_estimate_gb(profile_id, candidate_id)
