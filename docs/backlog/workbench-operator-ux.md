# Backlog — Workbench / operator UX

Goal: smooth path for **non-technical** teammates.  
**Operations guide:** [../runbooks/operations-guide.md](../runbooks/operations-guide.md)  
**Review prompts:** [../reviews/operator-ux-review-prompt.md](../reviews/operator-ux-review-prompt.md)

**Priority:** P0 = blocks/confuses; P1 = trust/polish; P2 = nice-to-have  
**Status:** open | in_progress | done

---

## Milestones

| Milestone | Scope | Target items |
|-----------|--------|--------------|
| **M1** | Operator unblockers | UX-001, 002, 006, 020–022, 043 |
| **M2** | Spark parity | UX-040, docs, download runbooks |
| **M3** | Polish | UX-007, 009, 014, progress UX |

---

## Workbench UI & events

| ID | P | Status | Owner | Issue | Acceptance criteria | Code / doc touchpoints |
|----|---|--------|-------|-------|---------------------|-------------------------|
| UX-001 | P0 | **done** | dev | Usage header ignored `model_comparison` GPU s | Header includes compare runs; label says “video + compare” | `events_db.summary`, `app.js` loadLedger |
| UX-002 | P1 | **done** | dev | Tier vs prompt set confusion | Usage column titled **Report tier** + Compare hint | `index.html`, operations-guide |
| UX-003 | P1 | open | dev | Health summary zeros | Summary matches ledger or hidden on 401 | `workbench/app.py` api_health |
| UX-004 | P1 | open | dev | ffmpeg false alarm | Hint in health panel | `index.html` health |
| UX-005 | P1 | open | dev | lm false alarm | Hint: LLM optional for Compare | operations-guide |
| UX-006 | P1 | open | dev | Long Compare jobs | Progress “run k/n” + don’t-close banner | `app.js` pollJobUntilDone |
| UX-007 | P2 | open | dev | No clip link in UI | Link or path copy when `output_path` set | Compare table |
| UX-008 | P1 | open | dev | API key rotate | Clear 401 message + restart hint | events_client / workbench |
| UX-009 | P2 | open | dev | Two CSV exports | Optional combined midterm export | `reporting.py` |
| UX-043 | P1 | **done** | dev | Output naming | Files `wan22_midterm_0` etc. | `comfy_client`, `comparison.py` |

---

## Compare / metrics

| ID | P | Status | Owner | Issue | Acceptance criteria | Touchpoints |
|----|---|--------|-------|-------|---------------------|-------------|
| UX-010 | P1 | **done** | dev | GPU s = wall clock | Glossary in operations-guide + Compare hint | docs |
| UX-011 | P1 | open | ops | VRAM empty | Doc: nvidia-smi on PATH | operations-guide |
| UX-012 | P1 | **done** | dev | TI2V vs T2V | Callout on Compare panel | `index.html` |
| UX-013 | P2 | open | dev | Negative prompt fixed | Document only | operations-guide |
| UX-014 | P1 | open | dev | Variant always “short” | Show — when unset in YAML | `comparison.py` display |
| UX-015 | P2 | **done** | dev | Seed vs frames | Glossary in operations-guide | docs |
| UX-044 | P1 | **done** | dev | Rubric not visible on Compare | Rubric panel from `rubric.yaml` | Compare UI |
| UX-045 | P1 | **done** | dev | Reviewer as iteration number | `reviewer_name` field + CSV column | `app.py`, `reporting.py` |

---

## Comfy / models

| ID | P | Status | Owner | Issue | Acceptance criteria | Touchpoints |
|----|---|--------|-------|-------|---------------------|-------------|
| UX-020 | P0 | open | ops | API vs UI export | Operator doc + lint script | `scripts/lint-workflow-export.py` |
| UX-021 | P0 | open | ops | Template overload | “5070 recommended” doc section | operations-guide |
| UX-022 | P0 | **done** | dev | Positive title / placeholder | `lint-workflow-export.py` exits 1 on bad JSON | script |
| UX-023 | P1 | **done** | ops | Windows folder layout | Canonical paths in operations-guide | docs |
| UX-024 | P1 | **done** | dev | extra_model_paths snippet | In operations-guide + spark doc | docs |
| UX-025 | P1 | **done** | dev | HF download friction | `scripts/download-wan-5070.ps1` | script |
| UX-026 | P2 | **done** | dev | Two Run buttons | Diagram in operations-guide | docs |

---

## Install / cross-model

| ID | P | Status | Owner | Issue | Acceptance criteria |
|----|---|--------|-------|-------|---------------------|
| UX-030 | P1 | open | dev | Kulla bash on Windows | Native tar extract in installer |
| UX-031 | P2 | open | dev | KULLA_ENABLED without Film | env preset doc |
| UX-040 | P1 | open | dev | Spark candidates UX | Disabled + tooltip on 5070 |
| UX-041 | P2 | open | team | Commercial baselines | Rubric-only checklist |
| UX-042 | P1 | open | team | 5070 vs PDF 4090 | Slide + CSV footnote |
| UX-050 | P1 | **done** | dev | Split operator docs | operations-guide.md |
| UX-051 | P1 | **done** | dev | Tier naming | Report tier label |

---

## Golden path (verified)

- Compare smoke_one → wan21 / wan22, metrics + events  
- Midterm flow documented phases 6–8  
- Rubric panel + reviewer name on Compare  
- Output basename on new Compare runs  

---

## Suggested next sprint

1. UX-006, UX-003, UX-020 (operator testing)  
2. Run [operator-ux-review-prompt.md](../reviews/operator-ux-review-prompt.md) and [peer-review-prompt.md](../reviews/peer-review-prompt.md) in new chats  
3. UX-040 before Spark hardware arrives  
