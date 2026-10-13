---
id: compaction-recovery
guid: 3031a33d-a809-422b-802e-5e98bbd30496
cluster: agent-protocols
node_type: topic_root
pinned: true
version: v0.5.0
spec_version: 0.9
status: stable
applies_to_modes:
  - all
depends_on: []
referenced_by: []
last_verified_against:
  ref: 2026-09-12
  date: 2026-09-12
---

# Compaction Recovery Protocol

## brief {#compaction-recovery-brief node:domain_brief}
Reusable protocol for AI coding agents doing multi-phase work that
spans more context than fits in a single window. Maintains an external
ledger (markdown file) so a post-compaction agent can walk back to the
last verified position and resume without re-deriving state or
trusting a summary that may have lost critical detail. Tested on
production codebases across multiple commits and compaction events with
zero working-memory items lost.

## problem {#compaction-recovery-problem node:architecture_note}
Long-running agent work — refactors, hardening passes, multi-phase implementations — accumulates more context than a single window holds. When the harness compacts, the agent loses:

- What it was about to do next
- What it had just finished
- What it noticed but has not fixed yet
- Why it made specific design decisions

Without a recovery protocol, the post-compaction agent either re-derives state from scratch (slow, error-prone) or trusts a summary that may have lost critical detail (silently wrong).

## ledger-structure {#compaction-recovery-ledger-structure node:architecture_note}
The external ledger is a markdown file (e.g. `HARDENING_LOG.md`, `MIGRATION_LOG.md`, `REFACTOR_LOG.md`) that holds five sections in order:

- **Current Position** header — the step the agent is on RIGHT NOW
- **Walk plan** — ordered list of files or tasks, with seeded issues at each
- **Completed entries** — for each finished step, a verification triple: commit hash + test path + source file:line, in the shape [#compaction-recovery-triple-shape] specifies and the serialization [#compaction-recovery-entry-serialization] fixes
- **Catch-all phase** — discoveries that are not part of the current step; logged here, never held in working memory
- **Recovery protocol** — verbatim instructions for the post-compaction self

Update the Current Position optimistically at the start of each step (the header is allowed to lead reality). Update the completed entry pessimistically — only after the commit lands.

## triple-shape {#compaction-recovery-triple-shape node:decision}
A verification triple is three legs, each resolvable on its own against the
repository as it stands right now: **the change, the check, and the site.** An
entry carrying fewer than three legs is a claim, not a checkpoint, and a
walk-back treats it as one.

| leg | field | names | resolves when |
|---|---|---|---|
| change | `commit` | the commit that landed the step | the hash resolves to a commit object **and** that commit is reachable from the current branch head |
| check | `test` | a test the project's standing test command can select and report — a path plus a selector, never a description of what was tested | the run's own report names that test and reports it passed |
| site | `site` | `path:line`, plus `anchor`: a fragment of that line's own text, long enough to be unique in the file | the anchor is found in the file at `path` |

**Reachability, not existence.** A hash that resolves to an object sitting on an
abandoned branch describes work no checkout carries. A hash that does not
resolve at all is worse than no hash: it has the shape of a checkpoint, it
survives review, and it fails only later, when someone recovering from a
compaction tries to use it.

**A named test, not a green suite.** "The suite was green" names no test, so a
test deleted between the entry and the walk-back reads exactly like a test that
passed. The check leg is satisfied by a report that names the test and its
result; a runner that cannot name the tests it ran cannot satisfy it.

**An anchor, because line numbers drift.** The anchor is what separates drift
from deletion. Found at a different line: the step's work is present and the
ledger's line number is stale — the leg passes and the ledger line is corrected
in place. Not found anywhere in the file: the work is not there and the leg
fails. Without an anchor a walk-back can only ask whether a line number is still
a line, which every long-enough file answers yes to.

**Verdicts.** A leg comes back `pass`, `fail`, or `unchecked`. `unchecked` is
reserved for a leg that could not be resolved at all — no repository, no runner,
file unreadable — and is never used for a leg that resolved to the wrong answer.
An entry is `verified` when all three legs pass; `failed` when any leg fails or
when the entry carries fewer than three legs; `unchecked` when no leg fails and
at least one leg is unchecked, and for an entry the ledger declares as written
before the shape existed ([#compaction-recovery-walk-back-contract]). An `unchecked` entry is never counted as verified
in any report.

**What is not a verification triple.** A precondition / action / postcondition
triple states what a step was meant to do; three fields of that shape record
intent, and intent cannot come back false. A timestamp, an author and a summary
are provenance. One property separates a verification triple from both:
**every leg can come back false against the repository as it stands right now.**
A field that cannot fail is not a leg.

**The recovery triple and the completion triple are different instruments.** The
recovery triple specified here — change, check, site — is recorded per completed
step and answers *did this step's work survive.* The completion triple in
[ref:kulla-protocol#kulla-protocol-completion] — commit hash + acceptance/test
id + live-probe output — is recorded per completion claim, is cited by a
verifier outside the executing pair, and answers *is this claim of "shipped"
true.* A third unit, the advisory triple in
[ref:advisory-recovery#advisory-recovery-verification-triple] — decision +
rationale + cited anchor — is what advisory sessions record in place of the
recovery triple, because such sessions ship no commits. A product that
implements one of the three has not thereby implemented the others.

## entry-serialization {#compaction-recovery-entry-serialization node:project_rule}
A completed entry carries its triple in one fenced block, the last block of
the entry, with the info string `kulla-verify`. Prose above it is the
agent's own; the block is the part a runtime reads.

````markdown
### W4-#7 — redact secrets before the fixture is written

Whatever the agent wants to say about the step, in its own words.

```kulla-verify
commit: 7cb12f4
test: crates/ks-domain/tests/secrets.rs::no_secrets_in_fixtures
site: crates/ks-domain/src/lib.rs:214
anchor: fn redact_secrets(
```
````

**Parsing rules, so that a half-written block fails loudly rather than
quietly.**

- Exactly four keys — `commit`, `test`, `site`, `anchor` — each once, in
  any order. A missing key is a missing leg. An unrecognised key makes the
  entry `failed` with reason `malformed-block`: a misspelled key would
  otherwise drop a leg silently, which is the failure this shape exists to
  prevent.
- `anchor` takes the rest of its line literally, colons and all, which is
  why it is a key of its own rather than a suffix of `site`.
- `test` names something a runner can select — a path plus a selector. A
  bare path, a directory, or a command that runs a suite is
  `failed / test-not-selectable`. "The suite" is not a test.
- A `site` whose value is not `path:line` is
  `failed / site-not-addressable`. A `commit` that is not a hash is
  `failed / commit-not-a-hash`.
- An unclosed block is `failed / malformed-block`. A block that never
  opened is an entry carrying no legs.

**A broken block and a bad value get different reasons.** `malformed-block`
is structural — an unrecognised key, an unclosed fence, a line that is not
`key: value` — and says the entry cannot be read. A value-level reason,
`test-not-selectable`, `site-not-addressable`, `commit-not-a-hash`, says
the entry was read and one leg cannot do its job. They are different
repairs and different counts: a run that folds value problems into
`malformed-block` over-reports structural breakage, and the person reading
the record cannot tell a writer that typed a key wrong from one that named
a file where a selector belongs. Any leg added to this block later takes a
reason of its own for the same argument.

**The example above is normative.** An implementation that rejects
`crates/ks-domain/tests/secrets.rs::no_secrets_in_fixtures` as a `test`
value is wrong: a selector with a path in front of it is the ordinary
case, and a rule reaching for "not a bare path" that asserts "not a path
at all" refuses exactly the shape this section specifies. Implementations
carry the example as a test case so a later narrowing fails loudly.
- Only completed entries carry a block. An entry for work in progress has
  nothing to verify and is not read by the walk.

**Where an anchor is ambiguous, the verdict is `unchecked`, not `failed`.**
An anchor that occurs more than once in the file at `path` leaves the walk
unable to say which line the entry meant. That is a walk that could not
determine, not a step whose work is gone — so the leg is
`unchecked / anchor-ambiguous`, it is reported, it never counts as
verified, and it does not halt. An anchor can become ambiguous long after
it was written, through a line someone else added; a `failed` there would
reset a position on the strength of somebody else's edit.

**The ledger's own structural minimum.** The walk needs three things from
the file and degrades rather than halting where they are absent.

- **Order.** Entries are appended, so file order is chronological and the
  walk reads them in reverse.
- **Current Position.** A `## Current Position` section naming the step,
  as `step: <step-id>`, optionally `phase: <name>`. A ledger with no
  Current Position at all is **not** a halt: the run says so and treats
  the newest entry as the position. A Current Position naming a step that
  does not exist is a halt, because the ledger is then describing work
  nobody can locate.
- **Phase.** Declared by `## Phase <name>` headings. Where a ledger
  declares none, the phase is the whole ledger. A run may bound what it
  examines — by count or by age — only by **declaring the bound in its
  record**: "examined the most recent 50 of 312 entries" is a bounded run
  anyone can read, and a silently bounded run is a verified count that
  means something other than what it says.
- **Where triples begin.** A line `triples-required-from: <step-id>` in
  the Current Position section, written by the agent that first writes a
  completed entry carrying a block — the writer knows the shape has
  started, and the reader is not the thing that decides it. Entries before
  that step are `unchecked (pre-shape)` per
  [#compaction-recovery-walk-back-contract]; where no declaration exists
  the boundary is inferred from the first entry that carries a block.

**A shape an agent will actually write.** Four lines at the end of an
entry it was writing anyway is the most this can cost before agents stop
writing entries, which is worse than a claim: an unwritten entry is a step
nobody can find, while a claim at least says where to look. The block is
deliberately not a form, not a schema file, and not a separate artefact —
it lives inside the entry it belongs to, and an agent that writes the
entry has already done the thinking the four lines record.

## first-principle {#compaction-recovery-first-principle node:decision}
> **The document is a hypothesis. The code is truth.**
> When they disagree, the code wins and the document gets corrected to match.

This is what makes recovery robust. The agent never trusts the ledger blindly — it always cross-checks against the actual codebase. Without this principle, a ledger entry that drifted from the code silently misdirects the recovering agent. With it, the walk-back's failures surface the actual position and the ledger is corrected rather than trusted.

## walk-back-validation {#compaction-recovery-walk-back node:project_rule}
**On every session start — compaction recovery, fresh start, or after a long pause — perform walk-back validation before touching code:**

1. Read the entire ledger.
2. Find the Current Position. Note the step.
3. Walk back through all prior completed entries in the current phase. For each, run the verification triple:
   - Does the named commit exist? `git log --oneline | grep "<id>"`
   - Does the named test exist and pass? Run the project's standing test command against the named path.
   - Does the named source line match what the entry claims? Read the file.
4. The entries that fail before the first entry that verifies are the actual current position. Discard the in-progress assumption and restart the oldest of them from scratch.
5. If all prior entries verify clean, restart the named Current Position step from scratch.
6. An entry that fails while newer entries verify is ledger rot, not a reset point: record it, correct the ledger, and leave the position where the walk put it.

The walk-back catches: mid-documentation failure (commit missing, grep returns empty); mid-fix failure (commit landed but log not updated — verification succeeds, advance past it); documentation drift (log says line 175, code shows line 182 — correct the log and continue).

A runtime that performs the walk rather than an agent performing it by hand follows [#compaction-recovery-walk-back-contract], which fixes the order, the verdicts, the halt rule and what the run records.

## walk-back-contract {#compaction-recovery-walk-back-contract node:project_rule}
The mechanical form of walk-back validation, written for a runtime that performs
the walk rather than an agent performing it by hand. The agent-facing steps are
[#compaction-recovery-walk-back]; the shape each entry is checked against is
[#compaction-recovery-triple-shape].

**Input.** The ledger file, the phase its Current Position names, the
repository, and the project's standing test command.

**Scope.** Every completed entry of the current phase. Entries of earlier phases
are out of scope for the run: neither verified nor counted.

**Entries written before the shape existed.** A ledger older than the
runtime carries entries with no legs at all, and verdicting them `failed`
halts the run on the third one — which would stop every session in every
project whose ledger predates the walk-back. The ledger declares the point
from which its entries carry triples. Entries before that point are
`unchecked (pre-shape)`: excluded from the halt count, never counted as
verified, and reported as their own number. Entries after it carrying
fewer than three legs are `failed`, because from that point a missing leg
is a writer that did not do its job. Where a ledger carries no declaration, **the boundary is inferred, not
written**: it is the first entry carrying a `kulla-verify` block, and the
run says the boundary was inferred rather than declared. A runtime cannot
retroactively verify what was never recorded, and pretending in either
direction is worse than saying which entries it could not check.

**Order.** Newest entry first, and on to the start of the phase. The walk does
not stop at the first entry that verifies: a verified tail says nothing about
the entries beneath it, and the ledger is never trusted for what the walk itself
can check.

**Resume position.** Walking newest-first, the entries that fail before the
first entry that verifies are the tail run. The resume position is the oldest
entry of the tail run; when the newest entry verifies, the resume position is
the ledger's Current Position. The step at the resume position restarts from
scratch per [#compaction-recovery-reset-point], never resumed from an estimated
midpoint, whatever the ledger claims about how far it got.

**A failure beneath a verified entry is ledger rot, not a reset.** An entry that
fails while newer entries verify describes a step the repository says later work
landed on top of — most often a test since renamed or a file since moved.
Restarting it would redo work whose successors are present. The run records the
failure, names it in the report, and annotates the entry with the leg that
failed and when — never rewrites the entry to read as verified. The resume
position does not move. Three such failures in a row still halt the run.

**The walk runs no tests.** A walk-back resolves the check leg against a
run report; it never starts a suite. A wake that ran the project's tests
would be something nobody waits for, and a check leg made optimistic
because no runner was reached is the failure this protocol exists to
refuse. Where no report is available the leg is
`unchecked / no-report` — honest, and visible in the count of entries
carrying a triple beside the count verified.

**Which report may answer.** A recorded report satisfies a check leg when
it **names the commit it ran against** and that commit is the entry's own
change leg or a descendant of it. A report that names no commit is
`unchecked / report-unattributed`: a green run from an unknown tree is
not evidence about this entry, and treating it as evidence is how a
walk-back comes to agree with whatever ran last. A project that wants its
check legs resolvable at wake time makes its runs emit an attributed
report; a project that does not gets `unchecked`, which is the true
answer.

**Batching the check leg.** One run of the standing suite may satisfy the check
leg of every entry whose named test that run's report names and reports as
passed. A test the report does not name is not covered by the run: it is checked
individually or its leg is `unchecked`. An exit code is not a report — no
batching may infer a pass for a named test from a green run that never named it.

**Halt.** Three consecutive `failed` entries halt the run where they are found.
A halted run restarts no step, writes no code, and surfaces itself to the
operator, who decides. Three failures in a row mean the ledger has lost its
correspondence with the repository, and resuming anywhere inside it builds on
fiction. A run also halts when the ledger cannot be parsed, and when the Current
Position names a step that is absent from the walk plan.

**Record.** The run is recorded before the agent acts on its result, in
whatever record the product keeps for the session — the ledger itself where
there is no other. The record carries when it ran, which agent ran it, the ledger path and phase, every entry
examined with its verdict, the failing or unchecked leg and the reason for each
entry that was not verified, the resume position, and the posture. A count on
its own is a self-report: nothing separates "47 entries verified" from
47 entries skipped except the rows behind the number.

**What a walk-back may write, and what it may not.** The walk may correct
what it has itself verified — the line number of a site whose anchor it
found elsewhere in the file — and it may append its own run record. It may
**not** author the ledger's `triples-required-from` declaration: that is a
statement about which entries are held to the shape, which belongs to
whoever writes entries, not to the reader that checks them. A reader that
authors structure on the ledger's behalf needs a permission the read never
needed, and acquires a failure mode nobody expects of a check.

**A write the walk cannot make is reported, never fatal.** A read-only
checkout, a denied file write, a locked file: the run continues, reports
the correction it could not make, and reaches a posture. A walk-back that
halted because it could not write would make the check unavailable exactly
where the record is most constrained.

**Posture.** `ready` when the run completed and no halt condition fired;
`halted` otherwise. Verified, failed and unchecked counts are reported
separately and the resume position is named; the wake report's ledger and
posture lines are specified in [ref:wake#wake-report].

## test-first-per-fix {#compaction-recovery-test-first node:project_rule}
**Every fix begins with a failing test that demonstrates the bug.**

The failing test is a recoverable checkpoint independent of the ledger:

- If compaction hits between writing the test and the fix: recovery sees the failing test in the file system, knows exactly what the work is, and restarts the fix.
- If compaction hits after the fix passes but before commit: the passing test plus the uncommitted source change tell the story.
- If compaction hits after commit but before log update: the commit message plus the diff are the source of truth for what happened.

## atomic-commits {#compaction-recovery-atomic-commits node:architecture_note}
One commit per logical issue. Commit message format includes a phase or issue identifier (e.g. `Phase 3 hardening #3:`, `Issue #42:`, `Migration step 5:`). The git log itself becomes part of the recovery story:

```
git log --oneline | grep "Phase 3 hardening"
```

This tells exactly which seeded issues are done, in order, with their resolution captured in commit-message form.

## catch-all-discipline {#compaction-recovery-catch-all node:guardrail}
**Never fix an off-topic discovery inline, and never hold it in working memory.**

When working on issue N, discoveries of problems unrelated to N must be handled as follows:

- Log the discovery to the designated catch-all phase with a `discovered while working on Phase X #N` provenance note.
- Do not fix inline. Inline fixes balloon the commit, mix concerns, and break the recovery story.
- Do not hold in working memory. Working memory is exactly what compaction destroys.

The catch-all becomes its own prioritized backlog later.

**Single exception:** if not fixing the discovered issue would block forward progress on the current fix (e.g. it is a critical bug in code the current fix depends on), promote it to an in-current-phase issue and address it next. Otherwise, defer unconditionally.

## reset-point-rule {#compaction-recovery-reset-point node:project_rule}
**If recovery determines the current step is half-done, restart the entire step — not from the estimated midpoint.**

Rationale: better to redo small work than to corrupt larger work; mid-step state is the hardest to verify; restarting from a known-good boundary is always cheap when test-first discipline is in place.

Implication: each step should be small enough that redoing it entirely is acceptable. If a step is so large that redoing it costs hours, it is effectively three steps and should be split before proceeding.

## empirical-results {#compaction-recovery-empirical-results node:architecture_note}
The protocol has been tested on production codebases by agents
operating under its discipline. The pattern that holds across runs:

- **Items lost to working-memory drop: zero.** Recovery walks back
  through verified entries until the first failure surfaces the actual
  position; nothing the agent had committed to the ledger is lost
  across compaction.
- **Recovery time per session start: approximately three minutes** —
  read the ledger, walk back, verify, resume. Independent of how many
  steps the prior session shipped.
- **Walk-back catches three failure modes** observed live:
  mid-documentation failure (commit missing, grep returns empty),
  mid-fix failure (commit landed but ledger not updated — verification
  succeeds, advance past it), and documentation drift (ledger says
  line 175, code shows line 182 — correct the ledger and continue).
- **Compaction-resilient across both planned and unplanned events** —
  agents have resumed cleanly from bedtime pauses, fresh-morning
  starts, mid-task auto-compactions, and harness restarts using the
  same walk-back ritual.

The protocol's return on investment scales with project size. For a
multi-commit session, the approximately 10% overhead (writing to the
ledger, walking back on start) pays back many times over in avoided
rework. The longer the session, the more dramatic the ratio —
walk-back time is roughly constant while re-deriving state from
scratch grows with the work the prior session shipped.

For the discovery-journey instance that originated this protocol and
the specific session metrics from it, see `CASE_STUDIES.md` §
ai-studio-solves-compaction-for-its-users.

## scope-limits {#compaction-recovery-scope-limits node:architecture_note}
This protocol is not a substitute for good testing (tests catch regressions; this protocol catches lost progress) and not a substitute for good architecture (scattered work across 30 files is not salvageable by any recovery protocol). It is also not optimized for happy-path single-session work — the overhead only justifies itself when the work spans multiple context windows with discrete, verifiable units.

Use the protocol when:

- The work spans more than a single context window.
- The work has multiple discrete units (issues, bugs, refactor steps) that can be sequenced.
- Each unit has clear acceptance criteria (passing test, working feature, satisfied invariant).
- Atomic commits per unit are feasible.

Skip the protocol when:

- The work is exploratory ("figure out why this is slow") with no defined units.
- The work is intrinsically interactive, with state living in the conversation rather than the code.

## adoption-checklist {#compaction-recovery-adoption-checklist node:architecture_note}
Steps to initialize the protocol for a new project:

1. Create the ledger file at a stable path.
2. Write the **Current Position** header (one step's worth).
3. Write the **Walk plan** as a table (file plus seeded issues per row).
4. Write the **Recovery Protocol** verbatim into the file so any future agent knows what to do.
5. Write the **Editing rules** (last-step log update, test-first, commit-per-issue, no scope creep).
6. Optional: write a one-line quote at the top: _"The document is a hypothesis. The code is truth."_

Setup cost: approximately 30 minutes for a substantial project. From then on, every commit plus log update is the protocol running.

## see-also
- [ref:advisory-recovery]
