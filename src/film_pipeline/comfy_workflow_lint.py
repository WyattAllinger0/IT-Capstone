"""Shared lint rules for ComfyUI API workflow JSON (used by scripts/lint-workflow-export.py)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator


def _node_iter(data: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for node in data.values():
        if isinstance(node, dict):
            yield node


def lint_compare_smoke(path: Path) -> list[str]:
    """Prompt + save checks for small smoke workflows."""
    errs: list[str] = []
    if not path.is_file():
        return [f"missing file: {path}"]
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if len(data) < 5:
        errs.append(f"{path.name}: too few nodes — likely placeholder, export API format from Comfy")
    has_positive = False
    has_save = False
    for node in _node_iter(data):
        meta = node.get("_meta") if isinstance(node.get("_meta"), dict) else {}
        title = str(meta.get("title") or "").lower()
        class_type = str(node.get("class_type") or "")
        if ("positive" in title and "clip" in class_type.lower()) or (
            "positive" in title and "text" in class_type.lower()
        ):
            has_positive = True
        if class_type in ("SaveVideo", "VHS_VideoCombine"):
            has_save = True
    if not has_positive:
        errs.append(f"{path.name}: no CLIP node with 'Positive' in title (prompt inject)")
    if not has_save:
        errs.append(f"{path.name}: no SaveVideo node found")
    return errs


def lint_wan22_reference_burst(path: Path) -> list[str]:
    """Burst I2V export: prompt, save, and a LoadImage Workbench can fill per clip."""
    errs = lint_compare_smoke(path)
    if not path.is_file():
        return errs
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    has_reference_loader = False
    for node in _node_iter(data):
        if str(node.get("class_type") or "") not in ("LoadImage", "ImageLoad"):
            continue
        meta = node.get("_meta") if isinstance(node.get("_meta"), dict) else {}
        title = str(meta.get("title") or "").lower()
        if "reference image" in title or "start image" in title:
            has_reference_loader = True
    if not has_reference_loader:
        errs.append(
            f"{path.name}: no LoadImage titled Reference Image (burst reference inject)"
        )
    return errs


def lint_wan22_fmlf_chain(path: Path) -> list[str]:
    """Chain I2V export using WanMultiFrameRefToVideo + injectable Tail ReferenceVideo."""
    errs = lint_compare_smoke(path)
    if not path.is_file():
        return errs
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    has_fmlf = False
    has_tail_title = False
    for node in _node_iter(data):
        if str(node.get("class_type") or "") == "WanMultiFrameRefToVideo":
            has_fmlf = True
        meta = node.get("_meta") if isinstance(node.get("_meta"), dict) else {}
        title = str(meta.get("title") or "").lower()
        if "tail" in title and "referencevideo" in title.replace(" ", ""):
            has_tail_title = True
    if not has_fmlf:
        errs.append(f"{path.name}: no WanMultiFrameRefToVideo node (FMLF chain export)")
    if not has_tail_title:
        errs.append(
            f"{path.name}: no node titled Tail ReferenceVideo (Workbench tail inject)"
        )
    return errs
