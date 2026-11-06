from __future__ import annotations

from pathlib import Path

from film_pipeline.comfy_workflow_lint import lint_wan22_fmlf_chain
from film_pipeline.segment_workflow import chain_conditioning_label, is_fmlf_chain_workflow
from film_pipeline.settings import repo_root


def test_chain_conditioning_fmlf_when_video_tail() -> None:
    p = Path("workflows/wan22/i2v_14b_fmlf_chain.json")
    assert chain_conditioning_label(p, prefer_video=True, tail_ok=True) == "fmlf_24f_video"


def test_chain_conditioning_tail_24f_standard() -> None:
    p = Path("workflows/wan22/i2v_14b_chain.json")
    assert chain_conditioning_label(p, prefer_video=True, tail_ok=True) == "tail_24f"


def test_chain_conditioning_fallback_no_tail() -> None:
    p = Path("workflows/wan22/i2v_14b_fmlf_chain.json")
    assert (
        chain_conditioning_label(p, prefer_video=False, tail_ok=False) == "single_frame_fallback"
    )


def test_is_fmlf_chain_workflow() -> None:
    assert is_fmlf_chain_workflow(Path("i2v_14b_fmlf_chain.json")) is True
    assert is_fmlf_chain_workflow(Path("i2v_14b_chain.json")) is False


def test_lint_fmlf_placeholder_passes() -> None:
    errs = lint_wan22_fmlf_chain(repo_root() / "workflows/wan22/i2v_14b_fmlf_chain.json")
    assert errs == []
