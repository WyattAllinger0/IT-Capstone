from film_pipeline.comfy_client import _inject_filename_prefix
from film_pipeline.comparison import comparison_output_basename


def test_comparison_output_basename_smoke_alias() -> None:
    assert comparison_output_basename("wan22", "smoke_one", 0) == "wan22_smoke_0"
    assert comparison_output_basename("wan21", "midterm", 3) == "wan21_midterm_3"


def test_inject_filename_prefix_save_video() -> None:
    workflow = {
        "9": {
            "class_type": "SaveVideo",
            "inputs": {"filename_prefix": "video/ComfyUI"},
        },
    }
    out = _inject_filename_prefix(workflow, "wan22_midterm_0")
    assert out["9"]["inputs"]["filename_prefix"] == "video/wan22_midterm_0"
