---
date: 2026-12-05
repo: oversteward
branch: feat/issue-861-grokbot-sweep
issues:
  - oversteward#861
session_kind: in-session-pickup
duration: "3h"
reviewer: PASS-WITH-FINDINGS findings=2 tokens=60000
---

# Trajectory — grokbot sweep: the ninth session-start sweep, with recorded verdicts

## Context

Grokbot, an outside marketing agent, files issues for estate sessions under the
`grokbot` label in the dispatch-target repo that owns each problem, and its
instructions treat filing as the ping. Nothing read them (OS#861), so the label
was an inert control: an issue read as "seen" to Grokbot while nobody had
looked. The estate map had just recorded the channel as seam S-15 (OS PR #862).

## Trajectory

Read `ci_red.py` / `oversteward.ci_red` and `operator_steps.py` for the sweep
and `record` shapes, and the board's transport for paging. `ci_red` refuses a
full page rather than paging; the board's `_counted` pages GraphQL to the end
and proves the rows against `totalCount`, so the sweep's connector reuses it
with its own query (number, title, newest comment; never a body).

The design turned on what "handled" means. The brief's three verdicts include
`answered`, and "closes the issue when the verdict is final" implies one verdict
is not final, so `answered` leaves the issue open for Grokbot's reply. That made
"has a verdict comment" too weak: a reply after an answer, or an open issue whose
newest verdict is `fixed` (reopened, or its close failed), would read handled
forever. The rule became: an open issue is handled only when its newest comment
is an `answered` verdict. That needs only the newest comment, so it is exact on
any thread length, and a failed close after a posted verdict fails safe.

The verdict marker is an HTML comment matched only at the very start of a
comment body, so Grokbot's prose, a bare "answered", a quoted verdict, and a
marker mid-comment all stay unhandled; each is a negative fixture.

The first build read one repository, named by a `grokbot:` block on its
registry context (the liveness sweep's `railway:` pattern), and treated a
missing label as "not configured". After round 1 the coordinator corrected the
scope: Grokbot files each issue in the repo that owns the problem (its first two
went to aigranthelper), so the sweep now reads every dispatch target, a repo
without the label is checked and holds none, and `record` takes `<repo>#<n>`.
The registry block was dropped; the estate map's S-15 row, which said Grokbot
filed only in marketing-manager, was corrected in the same change. The headline
also prints each repo's count, so a sweep that visited one repo cannot read as
one that visited all.

Renaming the CLAUDE.md heading to "nine sweeps" reddened three pins (ci_red,
backup, estate map) and ci_red's line count, all updated. The change touches
more than ten files because the brief named each surface (CLAUDE.md,
stepping-away, registry, tool registry, estate map and its renders); the pins
and renders are mechanical.

gaudi's warn tier flagged `record` at 36 lines (SMELL-003); the write half moved
to `_write_verdict`. The full suite passed before review (7344 passed).

Round 1 returned PASS-WITH-FINDINGS with four findings (self-report 70,000
tokens; harness: 27 input, 102,502 cache-creation, 1,203,401 cache-read, 10,613
output): a case-sensitive self-move check, docs claiming an authorship check
the code does not make, a fake that pre-selected the newest comment so
`comments(last: 1)` was never tested, and untested `--ref` validation. Each was
fixed with a fixture and its mutant seen red. Because the scope correction then
rewrote the service, the change went back for a delta round rather than
merging on the round-1 verdict.

Round 2 (delta since d8ca855) returned PASS-WITH-FINDINGS with two findings
(self-report 60,000 tokens; harness: 25 input, 65,507 cache-creation,
1,165,156 cache-read, 10,318 output). The multi-repo `record` could write to
any repository the token reaches, wider than the sweep reads; the issue key is
now held to the dispatch targets, as `ci_red record` holds its own to what the
sweep saw. And the self-move check had no fixture for a valid move that shares
only the repo or only the number; both were added. Each fix has its mutant
seen red; no further round, as a PASS-WITH-FINDINGS verdict takes none.

## What worked

- [design] Defining handled as "the newest comment is an `answered` verdict" — exact with one comment per issue, and a failed close or a reopen falls back to awaiting rather than to handled.
- [tooling] Reusing the board transport's `_counted` pager — pagination and the totalCount proof came with it, and the skip-pagination mutant is killed by the existing proof plus a three-page fixture.
- [process] Running the mutation pass one mutant at a time with Edit-and-restore, and reading each kill's assertion line — one kill turned out to be an unpack `ValueError`, not an assertion, and the test was tightened before review.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [process][hours] The brief scoped the sweep to one repository from the estate map's S-15 row, but Grokbot was already filing in aigranthelper — the row described intent, not observed behaviour → remedy: before scoping a sweep over an outside agent's channel, list where the label actually exists (`gh label list` across the dispatch targets).
- [functional][minutes] The test fake pre-selected the newest comment, so the query's `comments(last: 1)` could be flipped to `first` with every test green → remedy: make a fake honour the query's selection over the full fixture, never pre-shape the fixture to the answer.

- [tooling][minutes] Tried to wait on the full suite with `tail --pid` on a guessed PID — the wait never bound to pytest and ran to its timeout → remedy: wait on the output file with a background until-loop from the start.
- [process][trivial] A kill on `(comment,) = gh.writes` read as a kill but was a `ValueError` → remedy: assert the write list explicitly whenever a mutant targets the number of writes.

## What was learned

- [design] A label filter on a label that does not exist returns zero rows, so a sweep keyed on a label must say per repo whether the label exists, rather than print a bare zero → promote: doctrine.
- [design] Widening a sweep's read scope widens its write verb too unless the write is held to what the sweep reads — check the write's reach whenever the read's scope changes → promote: none.
- [functional] Where one verdict leaves an item open, "has a verdict" is not "handled"; judge by the newest comment instead → promote: none.

## Tools

- scripts/grokbot_triage.py sweep|record [NEW] — the ninth session-start sweep
- scripts/estate_map.py render --write [used] — regenerate the digest and slices
- scripts/tools/generate_tool_registry.py [used] — add the new script to the registry

## Open threads

- The sweep reaches only sessions that run it; Grokbot sees a verdict only once a session records one. Nothing alerts on an issue left awaiting for days.
- `fixed` and `answered` refs are free text; only a `moved` ref is verified.
