from __future__ import annotations

from pathlib import Path

import pytest

from film_pipeline.comfy_client import resolve_comfy_output_path


@pytest.fixture(autouse=True)
def clear_settings_cache() -> None:
    from film_pipeline.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_resolve_comfy_output_path_under_env_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clip = tmp_path / "video" / "seg_000.mp4"
    clip.parent.mkdir(parents=True)
    clip.write_bytes(b"fake")
    monkeypatch.setenv("COMFY_OUTPUT_DIR", str(tmp_path))
    resolved = resolve_comfy_output_path("video/seg_000.mp4")
    assert resolved == clip.resolve()
