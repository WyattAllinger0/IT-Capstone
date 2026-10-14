from film_pipeline.events_db import connect, init_db, insert_event, summary


def test_summary_includes_model_comparison_gpu_seconds(tmp_path) -> None:
    db = tmp_path / "events.db"
    conn = connect(db)
    init_db(conn)
    insert_event(
        conn,
        "c1",
        {
            "event_id": "c1",
            "event_type": "model_comparison",
            "gpu_seconds": 120.5,
            "host_profile": "5070",
        },
    )
    insert_event(
        conn,
        "v1",
        {
            "event_id": "v1",
            "event_type": "video_gen",
            "gpu_seconds": 10.0,
            "host_profile": "5070",
        },
    )
    s = summary(conn)
    assert s["total_events"] == 2
    assert s["video_gpu_seconds"] == 130.5
