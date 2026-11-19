from __future__ import annotations

from pathlib import Path

import pytest

from film_pipeline.profiles import (
    candidates_for_profile,
    resolve_chain_tail_discard_frames,
    tiers_for_profile,
)


@pytest.fixture(autouse=True)
def clear_settings_cache() -> None:
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_5070_excludes_production(repo_tmp: Path) -> None:
    tiers = tiers_for_profile("5070")
    ids = {t.id for t in tiers}
    assert "preview" in ids
    assert "production" not in ids


def test_spark_includes_production(repo_tmp: Path) -> None:
    tiers = tiers_for_profile("spark")
    ids = {t.id for t in tiers}
    assert "production" in ids


def test_5070_includes_wan22_candidate_not_hunyuan(repo_tmp: Path) -> None:
    ids = {c.id for c in candidates_for_profile("5070")}
    assert "wan21" in ids
    assert "wan22" in ids
    assert "hunyuan" not in ids
    assert "ltx23" not in ids


def test_spark_phase1_production_candidates(repo_tmp: Path) -> None:
    ids = {c.id for c in candidates_for_profile("spark")}
    assert ids >= {"wan22_14b", "ltx23", "hunyuan"}
    assert "wan22" not in ids  # 5B TI2V is 5070 consumer leg only


def test_unknown_profile_has_no_candidates(repo_tmp: Path) -> None:
    assert candidates_for_profile("no-such-profile") == []


def test_spark_chain_tail_discard_frames_default(repo_tmp: Path) -> None:
    assert resolve_chain_tail_discard_frames("spark") == 6
    assert resolve_chain_tail_discard_frames(None) == 6


def test_chain_tail_discard_frames_env_override(repo_tmp: Path, monkeypatch) -> None:
    monkeypatch.setenv("FILM_CHAIN_TAIL_DISCARD_FRAMES", "0")
    assert resolve_chain_tail_discard_frames("spark") == 0
