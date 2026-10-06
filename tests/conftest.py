from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
for p in (str(ROOT), str(SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)


@pytest.fixture
def repo_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Copy config into tmp repo root for profile tests."""
    monkeypatch.setenv("REPO_ROOT", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config" / "profiles").mkdir(parents=True)
    (tmp_path / "config").mkdir(exist_ok=True)
    import shutil

    shutil.copytree(ROOT / "config", tmp_path / "config", dirs_exist_ok=True)
    (tmp_path / "data" / "spool" / "pending").mkdir(parents=True)
    (tmp_path / "data" / "spool" / "ack").mkdir(parents=True)
    monkeypatch.setenv("EVENTS_API_KEY", "test-key")
    monkeypatch.setenv("EVENTS_STORE_URL", "http://testserver")
    return tmp_path
