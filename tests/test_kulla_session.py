from __future__ import annotations

import json
from pathlib import Path

import pytest

from film_pipeline import kulla_session
from film_pipeline.kulla_config import framework_installed


def test_run_planner_session_noop_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KULLA_ENABLED", "false")
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    assert kulla_session.run_planner_session(lambda: 42, purpose="test") == 42


def test_run_planner_session_requires_framework_when_enabled(
    repo_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REPO_ROOT", str(repo_tmp))
    monkeypatch.setenv("KULLA_ENABLED", "true")
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="kulla/framework"):
        kulla_session.run_planner_session(lambda: 1, purpose="plan")


def test_run_planner_session_writes_ledger(
    repo_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fw = repo_tmp / "kulla" / "framework"
    fw.mkdir(parents=True)
    (fw / "KULLA.md").write_text("# stub\n", encoding="utf-8")
    monkeypatch.setenv("REPO_ROOT", str(repo_tmp))
    monkeypatch.setenv("KULLA_ENABLED", "true")
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    assert framework_installed()
    out = kulla_session.run_planner_session(lambda: {"ok": True}, purpose="plan")
    assert out == {"ok": True}
    log = repo_tmp / "kulla" / "ledger" / "workbench-sessions.jsonl"
    lines = log.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) >= 2
    started = json.loads(lines[0])
    completed = json.loads(lines[-1])
    assert started["status"] == "started"
    assert completed["status"] == "completed"
    assert started["purpose"] == "plan"
