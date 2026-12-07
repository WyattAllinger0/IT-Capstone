from __future__ import annotations

import threading

from fastapi.testclient import TestClient

from film_pipeline import jobs


def test_request_cancel_sets_event_and_status() -> None:
    job_id = jobs.create_job(kind="burst_run")
    event = jobs.cancel_event(job_id)
    assert event is not None and not event.is_set()

    assert jobs.request_cancel(job_id) is True
    assert event.is_set()
    assert jobs.cancel_requested(job_id) is True
    assert jobs.get_job(job_id)["status"] == "stopping"
    assert jobs.get_job(job_id)["cancel_requested"] is True


def test_cancelled_background_job_ends_as_stopped() -> None:
    job_id = jobs.create_job(kind="burst_run")
    event = jobs.cancel_event(job_id)
    released = threading.Event()

    def work() -> dict:
        event.wait(timeout=5)
        released.set()
        return {"clips_ok": 2}

    jobs.run_in_background(job_id, work)
    jobs.request_cancel(job_id)
    assert released.wait(timeout=5)
    for _ in range(50):
        job = jobs.get_job(job_id)
        if job["status"] != "stopping":
            break
        threading.Event().wait(0.05)
    job = jobs.get_job(job_id)
    assert job["status"] == "stopped"
    assert job["result"] == {"clips_ok": 2}


def test_request_cancel_on_finished_job_is_a_no_op() -> None:
    job_id = jobs.create_job(kind="burst_run")
    jobs.update_job(job_id, status="completed", result={})
    assert jobs.request_cancel(job_id) is False


def test_stop_endpoint() -> None:
    from workbench.app import app

    client = TestClient(app)
    job_id = jobs.create_job(kind="burst_run")
    resp = client.post(f"/api/jobs/{job_id}/stop")
    assert resp.status_code == 200
    assert resp.json() == {
        "job_id": job_id,
        "stop_requested": True,
        "status": "stopping",
    }
    assert client.post("/api/jobs/not-a-job/stop").status_code == 404
