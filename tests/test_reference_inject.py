from __future__ import annotations

import json
from pathlib import Path

import pytest

from film_pipeline import comfy_client
from film_pipeline.comfy_client import (
    _inject_filename_prefix,
    _inject_reference_images,
    resolve_comfy_input_dir,
    stage_reference_image,
)
from film_pipeline.settings import repo_root


@pytest.fixture(autouse=True)
def clear_settings_cache() -> None:
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_input_dir_prefers_explicit_env(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("COMFY_INPUT_DIR", str(tmp_path / "in"))
    assert resolve_comfy_input_dir() == tmp_path / "in"


def test_input_dir_falls_back_to_output_sibling(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("COMFY_INPUT_DIR", raising=False)
    monkeypatch.setenv("COMFY_OUTPUT_DIR", str(tmp_path / "comfy" / "output"))
    assert resolve_comfy_input_dir() == tmp_path / "comfy" / "input"


def test_stage_reference_image_is_content_hashed_and_idempotent(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("COMFY_INPUT_DIR", str(tmp_path / "in"))
    src = tmp_path / "anchor.png"
    src.write_bytes(b"anchor")

    first = stage_reference_image(src)
    assert first.startswith("film-refs/") and first.endswith("_anchor.png")
    staged = tmp_path / "in" / first
    assert staged.read_bytes() == b"anchor"

    assert stage_reference_image(src) == first

    src.write_bytes(b"different")
    assert stage_reference_image(src) != first
    assert len(list((tmp_path / "in" / "film-refs").iterdir())) == 2


def test_stage_reference_image_missing_file(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("COMFY_INPUT_DIR", str(tmp_path / "in"))
    with pytest.raises(FileNotFoundError):
        stage_reference_image(tmp_path / "nope.png")


def test_inject_prefers_titled_loader() -> None:
    workflow = {
        "3": {"class_type": "LoadImage", "inputs": {"image": ""}, "_meta": {"title": "Scratch"}},
        "4": {
            "class_type": "LoadImage",
            "inputs": {"image": ""},
            "_meta": {"title": "Reference Image"},
        },
    }
    out = _inject_reference_images(workflow, "film-refs/ab_anchor.png")
    assert out["4"]["inputs"]["image"] == "film-refs/ab_anchor.png"
    assert out["3"]["inputs"]["image"] == ""


def test_inject_falls_back_to_first_load_image() -> None:
    workflow = {"7": {"class_type": "LoadImage", "inputs": {"image": "old.png"}}}
    out = _inject_reference_images(workflow, "film-refs/ab_anchor.png")
    assert out["7"]["inputs"]["image"] == "film-refs/ab_anchor.png"


def test_inject_fills_reference_sheet_loaders_in_title_order() -> None:
    workflow = {
        "1": {
            "class_type": "LoadImage",
            "inputs": {"image": ""},
            "_meta": {"title": "Reference Image 2"},
        },
        "2": {
            "class_type": "LoadImage",
            "inputs": {"image": ""},
            "_meta": {"title": "Reference Image 1"},
        },
    }
    out = _inject_reference_images(workflow, ["first.png", "second.png"])
    assert out["2"]["inputs"]["image"] == "first.png"
    assert out["1"]["inputs"]["image"] == "second.png"


def test_inject_without_loader_is_a_no_op() -> None:
    workflow = {"1": {"class_type": "CLIPTextEncode", "inputs": {"text": "hi"}}}
    assert _inject_reference_images(dict(workflow), "ref.png") == workflow


def test_committed_burst_placeholder_exposes_one_reference_loader() -> None:
    data = json.loads(
        (repo_root() / "workflows/wan22/i2v_14b_reference.json").read_text(encoding="utf-8")
    )
    assert comfy_client._reference_loader_ids(data) == ["3"]


def test_filename_prefix_keeps_burst_subfolders() -> None:
    workflow = {"9": {"class_type": "SaveVideo", "inputs": {"filename_prefix": "video/ComfyUI"}}}
    out = _inject_filename_prefix(workflow, "run1/p01_wide/run1_p01_i0001_s101")
    assert out["9"]["inputs"]["filename_prefix"] == "video/run1/p01_wide/run1_p01_i0001_s101"


def test_filename_prefix_drops_traversal_parts() -> None:
    workflow = {"9": {"class_type": "SaveVideo", "inputs": {"filename_prefix": "video/ComfyUI"}}}
    out = _inject_filename_prefix(workflow, "../../etc/./clip")
    assert out["9"]["inputs"]["filename_prefix"] == "video/etc/clip"


def test_burst_workflow_placeholder_passes_lint() -> None:
    from film_pipeline.comfy_workflow_lint import lint_wan22_reference_burst

    assert lint_wan22_reference_burst(repo_root() / "workflows/wan22/i2v_14b_reference.json") == []
