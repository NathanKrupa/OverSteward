---
date: 2026-12-05
repo: oversteward
branch: feat/issue-861-grokbot-sweep
issues:
  - oversteward#861
session_kind: in-session-pickup
duration: "90min"
---

# Trajectory — grokbot sweep: the ninth session-start sweep, with recorded verdicts

## Context

Grokbot, an outside marketing agent, files issues for estate sessions in the
private marketing-manager repository under the `grokbot` label, and its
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

Configuration is a `grokbot:` block on one registry context, following the
liveness sweep's `railway:` block, so "nothing configured" is a real state. A
404 on the repository or the label is exit 2 as well: GraphQL's label filter
returns zero issues for a label that does not exist, which would otherwise
print as a quiet zero.

Renaming the CLAUDE.md heading to "nine sweeps" reddened three pins (ci_red,
backup, estate map) and ci_red's line count, all updated. The change touches
more than ten files because the brief named each surface (CLAUDE.md,
stepping-away, registry, tool registry, estate map and its renders); the pins
and renders are mechanical.

gaudi's warn tier flagged `record` at 36 lines (SMELL-003); the write half moved
to `_write_verdict`. The full suite passed before review (7344 passed).

## What worked

- [design] Defining handled as "the newest comment is an `answered` verdict" — exact with one comment per issue, and a failed close or a reopen falls back to awaiting rather than to handled.
- [tooling] Reusing the board transport's `_counted` pager — pagination and the totalCount proof came with it, and the skip-pagination mutant is killed by the existing proof plus a three-page fixture.
- [process] Running the mutation pass one mutant at a time with Edit-and-restore, and reading each kill's assertion line — one kill turned out to be an unpack `ValueError`, not an assertion, and the test was tightened before review.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [tooling][minutes] Tried to wait on the full suite with `tail --pid` on a guessed PID — the wait never bound to pytest and ran to its timeout → remedy: wait on the output file with a background until-loop from the start.
- [process][trivial] A kill on `(comment,) = gh.writes` read as a kill but was a `ValueError` → remedy: assert the write list explicitly whenever a mutant targets the number of writes.

## What was learned

- [design] A label filter on a label that does not exist returns zero rows, so a sweep keyed on a label must check the label exists before it can report zero → promote: doctrine.
- [functional] Where one verdict leaves an item open, "has a verdict" is not "handled"; judge by the newest comment instead → promote: none.

## Tools

- scripts/grokbot_triage.py sweep|record [NEW] — the ninth session-start sweep
- scripts/estate_map.py render --write [used] — regenerate the digest and slices
- scripts/tools/generate_tool_registry.py [used] — add the new script to the registry

## Open threads

- The sweep reaches only sessions that run it; Grokbot sees a verdict only once a session records one. Nothing alerts on an issue left awaiting for days.
- `fixed` and `answered` refs are free text; only a `moved` ref is verified.
