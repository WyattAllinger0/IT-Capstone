from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from film_pipeline.settings import repo_root

CONFIG_NAME = "config/prompting-variants.yaml"


def _config_path(config_dir: Path | None = None) -> Path:
    if config_dir is not None:
        return config_dir / "prompting-variants.yaml"
    return repo_root() / CONFIG_NAME


def load_prompting_variants(config_dir: Path | None = None) -> dict[str, Any]:
    path = _config_path(config_dir)
    if not path.is_file():
        return {"default_variant": None, "variants": []}
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    variants = list(data.get("variants") or [])
    return {
        "default_variant": data.get("default_variant"),
        "variants": variants,
    }


def variant_ids(config_dir: Path | None = None) -> set[str]:
    cfg = load_prompting_variants(config_dir)
    return {str(v["id"]) for v in cfg["variants"] if v.get("id")}


def effective_variant_id(variant_id: str | None, config_dir: Path | None = None) -> str | None:
    if variant_id:
        return variant_id
    cfg = load_prompting_variants(config_dir)
    default = cfg.get("default_variant")
    return str(default) if default else None


def resolve_variant(variant_id: str | None, config_dir: Path | None = None) -> dict[str, Any] | None:
    if not variant_id:
        return None
    cfg = load_prompting_variants(config_dir)
    for v in cfg["variants"]:
        if str(v.get("id")) == variant_id:
            return v
    return None


def planner_system_suffix(variant_id: str | None, config_dir: Path | None = None) -> str:
    v = resolve_variant(effective_variant_id(variant_id, config_dir), config_dir)
    if not v:
        return ""
    instruction = str(v.get("planner_instruction") or "").strip()
    if not instruction:
        return ""
    return f"\n\nVariant ({v.get('id')}): {instruction}"
