from __future__ import annotations

import threading
import time

from film_pipeline.comfy_pool import url_lock


def test_url_lock_serializes_same_base() -> None:
    lock = url_lock("http://127.0.0.1:8188/")
    overlap = threading.Event()

    def worker() -> None:
        with lock:
            assert not overlap.is_set()
            overlap.set()
            time.sleep(0.05)
            overlap.clear()

    threads = [threading.Thread(target=worker) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=2.0)
        assert not t.is_alive()
