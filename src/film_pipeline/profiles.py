from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from film_pipeline.settings import get_settings, repo_root


@dataclass(frozen=True)
class TierInfo:
    id: str
    label: str
    wan_version: str
    vram_hint_gb: int
    workflow: str


@dataclass(frozen=True)
class CandidateInfo:
    id: str
    label: str
    workflow: str
    license: str
    vram_hint_gb: int


@dataclass(frozen=True)
class ProfileInfo:
    id: str
    label: str
    allowed_tiers: list[str]
    default_tier: str | None
    notes: str | None = None
    comfy_comparison_timeout_s: float | None = None
    comfy_comparison_poll_s: float | None = None


def _load_yaml(path: Path) -> Any:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def _catalog_path(config_dir: Path | None = None) -> Path:
    return (config_dir or repo_root() / "config") / "model-catalog.yaml"


def load_profiles(config_dir: Path | None = None) -> dict[str, ProfileInfo]:
    root = config_dir or repo_root() / "config" / "profiles"
    profiles: dict[str, ProfileInfo] = {}
    for path in sorted(root.glob("*.yaml")):
        data = _load_yaml(path)
        pid = str(data["id"])
        timeout = data.get("comfy_comparison_timeout_s")
        poll = data.get("comfy_comparison_poll_s")
        profiles[pid] = ProfileInfo(
            id=pid,
            label=data["label"],
            allowed_tiers=list(data.get("allowed_tiers", [])),
            default_tier=data.get("default_tier"),
            notes=data.get("notes"),
            comfy_comparison_timeout_s=float(timeout) if timeout is not None else None,
            comfy_comparison_poll_s=float(poll) if poll is not None else None,
        )
    return profiles


def resolve_comparison_timeout_s(
    *,
    host_profile: str | None,
    override: float | None = None,
) -> float:
    if override is not None:
        return override
    if os.environ.get("COMFY_COMPARISON_TIMEOUT_S") is not None:
        return float(os.environ["COMFY_COMPARISON_TIMEOUT_S"])
    if host_profile:
        prof = load_profiles().get(host_profile)
        if prof and prof.comfy_comparison_timeout_s is not None:
            return prof.comfy_comparison_timeout_s
    return get_settings().comfy_comparison_timeout_s


def resolve_comparison_poll_s(
    *,
    host_profile: str | None,
    override: float | None = None,
) -> float:
    if override is not None:
        return override
    if os.environ.get("COMFY_COMPARISON_POLL_S") is not None:
        return float(os.environ["COMFY_COMPARISON_POLL_S"])
    if host_profile:
        prof = load_profiles().get(host_profile)
        if prof and prof.comfy_comparison_poll_s is not None:
            return prof.comfy_comparison_poll_s
    return get_settings().comfy_comparison_poll_s


def load_tiers(config_dir: Path | None = None) -> dict[str, TierInfo]:
    data = _load_yaml(_catalog_path(config_dir))
    tiers: dict[str, TierInfo] = {}
    for tid, t in data.get("tiers", {}).items():
        tiers[tid] = TierInfo(
            id=tid,
            label=t["label"],
            wan_version=t.get("wan_version", ""),
            vram_hint_gb=int(t.get("vram_hint_gb", 0)),
            workflow=t["workflow"],
        )
    return tiers


def load_candidates(config_dir: Path | None = None) -> dict[str, CandidateInfo]:
    data = _load_yaml(_catalog_path(config_dir))
    candidates: dict[str, CandidateInfo] = {}
    for cid, c in data.get("candidates", {}).items():
        candidates[cid] = CandidateInfo(
            id=cid,
            label=c["label"],
            workflow=c["workflow"],
            license=c.get("license", ""),
            vram_hint_gb=int(c.get("vram_hint_gb", 0)),
        )
    return candidates


def tiers_for_profile(profile_id: str) -> list[TierInfo]:
    profiles = load_profiles()
    tiers = load_tiers()
    prof = profiles.get(profile_id)
    if not prof:
        return []
    return [tiers[t] for t in prof.allowed_tiers if t in tiers]


def candidates_for_profile(profile_id: str) -> list[CandidateInfo]:
    path = _catalog_path()
    data = _load_yaml(path)
    raw = data.get("candidates", {})
    out: list[CandidateInfo] = []
    for cid, c in raw.items():
        min_profiles = [str(p) for p in c.get("min_profiles", [])]
        if profile_id not in min_profiles:
            continue
        out.append(
            CandidateInfo(
                id=cid,
                label=c["label"],
                workflow=c["workflow"],
                license=c.get("license", ""),
                vram_hint_gb=int(c.get("vram_hint_gb", 0)),
            )
        )
    return out


def workflow_path_for_tier(tier_id: str) -> Path:
    tiers = load_tiers()
    tier = tiers[tier_id]
    return repo_root() / tier.workflow


def workflow_path_for_candidate(candidate_id: str, config_dir: Path | None = None) -> Path:
    candidates = load_candidates(config_dir)
    if candidate_id not in candidates:
        raise KeyError(f"Unknown candidate: {candidate_id}")
    return repo_root() / candidates[candidate_id].workflow


def candidate_report_tier(candidate_id: str, config_dir: Path | None = None) -> str | None:
    data = _load_yaml(_catalog_path(config_dir))
    raw = (data.get("candidates") or {}).get(candidate_id) or {}
    tier = raw.get("report_tier")
    return str(tier) if tier else None
