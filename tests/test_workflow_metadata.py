from __future__ import annotations

from film_pipeline.workflow_metadata import extract_workflow_run_metadata


def test_extract_wan_like_fields() -> None:
    workflow = {
        "1": {
            "class_type": "WanVideo",
            "inputs": {"width": 832, "height": 480, "num_frames": 49, "fps": 16, "steps": 20},
        }
    }
    meta = extract_workflow_run_metadata(workflow)
    assert meta["width"] == 832
    assert meta["height"] == 480
    assert meta["resolution"] == "832x480"
    assert meta["clip_frames"] == 49
    assert abs(meta["clip_length_s"] - 49 / 16) < 0.01
