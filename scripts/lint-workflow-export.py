#!/usr/bin/env python3
"""Validate Comfy API workflow exports for Workbench Compare (UX-022)."""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from film_pipeline.comfy_workflow_lint import (  # noqa: E402
    lint_compare_smoke,
    lint_wan22_fmlf_chain,
    lint_wan22_reference_burst,
)

WORKFLOWS_SMOKE = [
    REPO / "workflows/wan21/t2v_13b_smoke.json",
    REPO / "workflows/wan22/ti2v_5b_smoke.json",
]

# Optional Wan 14B exports — placeholders until operator replaces with real Comfy exports
FMLF_CHAIN = REPO / "workflows/wan22/i2v_14b_fmlf_chain.json"
REFERENCE_BURST = REPO / "workflows/wan22/i2v_14b_reference.json"
T2V_PRODUCTION = REPO / "workflows/wan22/t2v_14b_production.json"


def main() -> int:
    all_errs: list[str] = []
    for wf in WORKFLOWS_SMOKE:
        all_errs.extend(lint_compare_smoke(wf))
    if FMLF_CHAIN.is_file():
        all_errs.extend(lint_wan22_fmlf_chain(FMLF_CHAIN))
    else:
        print(
            f"skip: {FMLF_CHAIN.name} not present yet (export on Spark, see wan22-chain-workflow-workbook.md Part 2c)",
            file=sys.stderr,
        )
    if REFERENCE_BURST.is_file():
        all_errs.extend(lint_wan22_reference_burst(REFERENCE_BURST))
    else:
        print(
            f"skip: {REFERENCE_BURST.name} not present yet "
            "(export on Spark, see wan22-reference-burst-workflow.md)",
            file=sys.stderr,
        )
    if T2V_PRODUCTION.is_file():
        all_errs.extend(lint_compare_smoke(T2V_PRODUCTION))
    else:
        print(
            f"skip: {T2V_PRODUCTION.name} not present yet "
            "(export on Spark, see wan22-burst-t2v-workflow.md)",
            file=sys.stderr,
        )
    if all_errs:
        for e in all_errs:
            print(e, file=sys.stderr)
        return 1
    print("OK: workflow exports look usable for Compare")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
