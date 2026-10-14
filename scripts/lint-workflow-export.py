#!/usr/bin/env python3
"""Validate Comfy API workflow exports for Workbench Compare (UX-022)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORKFLOWS = [
    REPO / "workflows/wan21/t2v_13b_smoke.json",
    REPO / "workflows/wan22/ti2v_5b_smoke.json",
]


def lint(path: Path) -> list[str]:
    errs: list[str] = []
    if not path.is_file():
        return [f"missing file: {path}"]
    data = json.loads(path.read_text(encoding="utf-8"))
    if len(data) < 5:
        errs.append(f"{path.name}: too few nodes — likely placeholder, export API format from Comfy")
    has_positive = False
    has_save = False
    for node in data.values():
        if not isinstance(node, dict):
            continue
        meta = node.get("_meta") if isinstance(node.get("_meta"), dict) else {}
        title = str(meta.get("title") or "").lower()
        if "positive" in title and "clip" in str(node.get("class_type", "")).lower() or (
            "positive" in title and "text" in str(node.get("class_type", "")).lower()
        ):
            has_positive = True
        if node.get("class_type") in ("SaveVideo", "VHS_VideoCombine"):
            has_save = True
    if not has_positive:
        errs.append(f"{path.name}: no CLIP node with 'Positive' in title (prompt inject)")
    if not has_save:
        errs.append(f"{path.name}: no SaveVideo node found")
    return errs


def main() -> int:
    all_errs: list[str] = []
    for wf in WORKFLOWS:
        all_errs.extend(lint(wf))
    if all_errs:
        for e in all_errs:
            print(e, file=sys.stderr)
        return 1
    print("OK: workflow exports look usable for Compare")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
