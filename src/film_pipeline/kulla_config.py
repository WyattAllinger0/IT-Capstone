from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from film_pipeline.settings import repo_root


def kulla_root() -> Path:
    return repo_root() / "kulla"


def framework_installed() -> bool:
    return (kulla_root() / "framework" / "KULLA.md").is_file()


@lru_cache
def load_kulla_yaml() -> dict[str, Any]:
    path = repo_root() / "config" / "kulla.yaml"
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}
