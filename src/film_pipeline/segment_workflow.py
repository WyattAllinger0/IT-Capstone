"""Segment chain workflow path helpers."""
from __future__ import annotations

from pathlib import Path

from film_pipeline.profiles import segment_defaults_for_profile
from film_pipeline.settings import repo_root


def chain_i2v_workflow_path_for_profile(profile: str) -> Path:
    defaults = segment_defaults_for_profile(profile)
    rel = defaults.get("chain_i2v_workflow")
    if rel:
        return repo_root() / str(rel)
    from film_pipeline.profiles import workflow_path_for_candidate

    return workflow_path_for_candidate(str(defaults.get("candidate_id") or "wan22_14b"))


def chain_conditioning_label(i2v_path: Path, *, prefer_video: bool, tail_ok: bool) -> str:
    """Map chain I2V file + tail extract outcome to manifest chain_conditioning."""
    stem = i2v_path.stem.lower()
    if not tail_ok:
        return "single_frame_fallback"
    if prefer_video and "fmlf" in stem:
        return "fmlf_24f_video"
    if prefer_video:
        return "tail_24f"
    return "single_frame_fallback"


def is_fmlf_chain_workflow(i2v_path: Path) -> bool:
    return "fmlf" in i2v_path.stem.lower()
