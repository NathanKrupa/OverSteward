---
date: 2026-12-17
repo: oversteward
branch: feat/issue-891-north-star-review
issues:
  - oversteward#891
session_kind: in-session-pickup
duration: 25min
reviewer: PASS-WITH-FINDINGS findings=3 tokens=unknown (harness usage: output 13826, cache read 1264074, cache creation 122365)
---

# Trajectory — a weekly north-star review as the tenth session-start sweep

## Context

OS#891 asks for a recurring re-read of each repo's north star against what
merged, placed in the session-start sweeps so an unrecorded review stays at the
head of the queue. It builds on two PRs merged the same day: OS#893's
`north_star:` registry key and its reader, and OS#892's `North star:` line
matcher. The scorecard producer (grantspider#4466) was still in flight, so the
sweep was built against a fixture command emitting its documented
`north-star-scorecard/1` shape, and grantspider's registry entry was left
without a `scorecard:` key for the orchestrating session to add.

## Trajectory

Read the two merged building blocks first, then the closest sweep (stage
health) for the script/service/render split and the correction ledger (OS#691)
for the closing-row shape, which this ledger mirrors: `measured` rows and the
run's `closed` row are appended in one write, and a measurement counts only
once its run has closed. The one decision the brief left open was the exit for
a due repo that declares no scorecard: it prints a NOT CONFIGURED line and no
table, and exits 2, the estate's "nothing was configured to look", so it can
never read as a measured week; 1 outranks 2 when both occur. Merged PRs are read
through GitHub search page by page and proved against the search's
`issueCount`, since the board's `_counted` helper reads only
`repository.<connection>`. A live read of grantspider's staging returned 57 PRs
merged in the week, none yet carrying a `North star:` line.

The mutation pass (48 mutants, by file) found three survivors on the first run.
Two were weak ledger fixtures: each malformed-row fixture tripped an earlier
check (a missing key) before the one under test, so removing the required-keys
check or the UTC-offset check left them green; the fixtures were rebuilt to
reach each check alone. The third indicted the code: the first flag's
"has a prior verdict" guard was redundant, because a row with no prior value
already reads as moved, so the guard was removed rather than pinned.

Round 1 came back PASS-WITH-FINDINGS with three pins, each a mutant that the
suite left green: last week's column and `record` both read the right row only
because no fixture held a verdict and a newer measurement together; a first
review's null-valued row relied on an untested `has_previous` term; and the
merged-PR read's changed-count conjunct had no fixture. Each got one fixture,
and each reviewer mutant was re-run red against it.

## What worked

- [design] Injecting the clock, the scorecard runner and the merged-PR reader into one `sweep()` — every acceptance bullet became a fixture test with no network, and the live registry run needed nothing but a scratch `HOME` for the ledger.
- [tooling] A mutation script applying exact-string mutants and reading the kill list by test name — it separated three survivors from 45 kills in one run, and flagged invalid mutants by pattern count before running anything.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [functional][minutes] Ledger-parse fixtures that were malformed in two ways at once — the first check raised before the one under test, so mutating the second check left them green → remedy: build each negative fixture malformed in exactly the one way its check refuses.
- [process][minutes] The reviewer wait loop watched a fixed `review1.done` name in the session scratchpad, which an earlier run had already left there — it ended at once, and the verdict check ran on an empty capture and recorded a blind round that never happened → remedy: wait on the reviewer's PID (`timeout N tail --pid`), never on a fixed-name marker in a shared scratchpad.
- [process][trivial] `git checkout -b` after `cd <worktree>` was refused by the main-worktree guard — the hook judged the command before the `cd` took effect → remedy: rename the session branch with `git -C <worktree> branch -m`.

## What was learned

- [design] A survivor on a guard that another rule already implies is a redundancy finding, not a missing test — removing the guard is the fix, pinning it adds decoration → promote: none.
- [functional] A selector fixture must hold every row kind the selector chooses between — a "newest verdict" test with no measured rows cannot tell the verdict from the measurement → promote: none.
- [process] Changing the session-start sweep count ripples into three other sweeps' doctrine tests that assert the heading — grep the tests for the heading before scoping the file count → promote: none.

## Tools

- `scripts/north_star_review.py` [NEW] — the weekly north-star review sweep and its `record` verdict.
- `scripts/estate_map.py render --write` / `check` [used] — claim the new modules under os.session-sweeps.
- `scripts/tools/generate_tool_registry.py` [used] — register the new script.

## Open threads

- The orchestrating session adds `scorecard:` to grantspider's `north_star` entry once grantspider#4466 merges and the command exists on the branch the primary GS checkout runs (`main`); until then the sweep exits 2 for grantspider by design.
- A PR body with no `North star:` line is listed as `none`; falling back to the linked issue's body was left out.
