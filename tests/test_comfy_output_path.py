from __future__ import annotations

from film_pipeline.comfy_client import best_effort_output_path


def test_output_path_from_gifs() -> None:
    history = {
        "outputs": {
            "9": {"gifs": [{"filename": "clip_00001.mp4", "subfolder": "video"}]},
        }
    }
    assert best_effort_output_path(history) == "video/clip_00001.mp4"


def test_output_path_missing_outputs() -> None:
    assert best_effort_output_path({}) is None
