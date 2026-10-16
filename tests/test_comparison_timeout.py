from __future__ import annotations

import pytest

from film_pipeline.profiles import resolve_comparison_poll_s, resolve_comparison_timeout_s


@pytest.fixture(autouse=True)
def _clear_comparison_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COMFY_COMPARISON_TIMEOUT_S", raising=False)
    monkeypatch.delenv("COMFY_COMPARISON_POLL_S", raising=False)


def test_spark_profile_comparison_timeout_and_poll() -> None:
    assert resolve_comparison_timeout_s(host_profile="spark") == 21600.0
    assert resolve_comparison_poll_s(host_profile="spark") == 300.0


def test_5070_profile_uses_settings_defaults() -> None:
    assert resolve_comparison_timeout_s(host_profile="5070") == 1800.0
    assert resolve_comparison_poll_s(host_profile="5070") == 300.0


def test_env_overrides_spark_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COMFY_COMPARISON_TIMEOUT_S", "999")
    monkeypatch.setenv("COMFY_COMPARISON_POLL_S", "60")
    assert resolve_comparison_timeout_s(host_profile="spark") == 999.0
    assert resolve_comparison_poll_s(host_profile="spark") == 60.0


def test_kwarg_override_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COMFY_COMPARISON_TIMEOUT_S", "999")
    assert (
        resolve_comparison_timeout_s(host_profile="spark", override=42.0) == 42.0
    )
    assert resolve_comparison_poll_s(host_profile="spark", override=7.0) == 7.0
