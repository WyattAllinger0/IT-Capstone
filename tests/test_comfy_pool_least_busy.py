from __future__ import annotations

import threading

from film_pipeline import comfy_pool


def test_least_busy_spreads_concurrent_picks(monkeypatch) -> None:
    comfy_pool._pending_assignments.clear()
    comfy_pool._pick_rr_counter = 0
    monkeypatch.setattr(comfy_pool, "_queue_depth", lambda _url: 0)

    urls = [
        "http://127.0.0.1:8188",
        "http://127.0.0.1:8191",
        "http://127.0.0.1:8192",
    ]
    chosen: list[str] = []
    lock = threading.Lock()

    def pick() -> None:
        url = comfy_pool._least_busy_url(urls)
        with lock:
            chosen.append(url)

    threads = [threading.Thread(target=pick) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=2.0)
        assert not t.is_alive()

    assert set(chosen) == set(urls)


def test_least_busy_prefers_lower_remote_depth(monkeypatch) -> None:
    comfy_pool._pending_assignments.clear()
    comfy_pool._pick_rr_counter = 0
    depths = {
        "http://127.0.0.1:8188": 2,
        "http://127.0.0.1:8191": 0,
        "http://127.0.0.1:8192": 1,
    }
    monkeypatch.setattr(
        comfy_pool, "_queue_depth", lambda url: depths[url.rstrip("/")]
    )

    pick = comfy_pool._least_busy_url(list(depths))
    assert pick == "http://127.0.0.1:8191"
    comfy_pool.note_comfy_url_queued(pick)


def test_abort_noop_when_reservation_already_released() -> None:
    comfy_pool._pending_assignments.clear()
    urls = ["http://127.0.0.1:8188"]
    comfy_pool._least_busy_url(urls)
    comfy_pool.note_comfy_url_queued(urls[0])
    assert not comfy_pool._pending_assignments
    comfy_pool.abort_comfy_url_assignment(urls[0])
    assert not comfy_pool._pending_assignments


def test_pending_reservation_steers_second_pick(monkeypatch) -> None:
    comfy_pool._pending_assignments.clear()
    comfy_pool._pick_rr_counter = 0
    monkeypatch.setattr(comfy_pool, "_queue_depth", lambda _url: 0)

    urls = [
        "http://127.0.0.1:8188",
        "http://127.0.0.1:8191",
        "http://127.0.0.1:8192",
    ]
    first = comfy_pool._least_busy_url(urls)
    second = comfy_pool._least_busy_url(urls)
    assert first != second
    comfy_pool.abort_comfy_url_assignment(first)
    comfy_pool.abort_comfy_url_assignment(second)