from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from film_pipeline.ledger import emit, sync_pending


@pytest.fixture(autouse=True)
def clear_settings_cache() -> None:
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_spool_cleared_on_ack(repo_tmp: Path) -> None:
    pending = repo_tmp / "data" / "spool" / "pending"
    with patch("film_pipeline.ledger._post_event", return_value=(201, {"status": "inserted"})):
        result = emit("llm_call", total_tokens=42, outcome="ok")
    assert result["stored"] is True
    assert list(pending.glob("*.json")) == []


def test_spool_kept_on_failure(repo_tmp: Path) -> None:
    pending = repo_tmp / "data" / "spool" / "pending"
    with patch("film_pipeline.ledger._post_event", side_effect=Exception("network down")):
        result = emit("video_gen", tier="preview", outcome="error")
    assert result["stored"] is False
    assert len(list(pending.glob("*.json"))) == 1


def test_sync_drains_pending(repo_tmp: Path) -> None:
    pending = repo_tmp / "data" / "spool" / "pending"
    with patch("film_pipeline.ledger._post_event", side_effect=Exception("network down")):
        emit("video_gen", tier="preview", outcome="ok")
    assert len(list(pending.glob("*.json"))) == 1
    with patch("film_pipeline.ledger._post_event", return_value=(200, {"status": "duplicate"})):
        synced, remaining = sync_pending()
    assert synced == 1
    assert remaining == 0
