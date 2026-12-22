---
date: 2026-12-22
repo: oversteward
branch: fix/issue-413-triage-buckets
issues:
  - oversteward#413
  - oversteward#567
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=2 tokens=unknown (harness: 96542 cache-write, 359803 cache-read, 7351 output)
---

# Trajectory — The backlog triage verifies every close, buckets every issue, and refuses a cut list

## Context

The staleness-triage workflow could hand back a close nobody had checked, print a
crashed classifier as "keep" (OS#413), and drop the oldest issues of a large repo
without a word (OS#567).

## Trajectory

**Testing without spending.** The workflow is a script for the Workflow tool, with a
top-level `return` and `await`, so node cannot import it, and running it launches an
agent per issue. The tests run the whole shipped file under node with `agent`,
`parallel` and `pipeline` stubbed to the tool's documented contract. That was better
than extracting functions: two of the holes were in how the script used the tool.

**The tool swallows exceptions.** `parallel` and `pipeline` turn a throw into a null.
So a truncation check thrown where the list is read would have vanished, and the
repo would have contributed no issues in silence. The checks run after `parallel`
returns, and before any baseline agent starts. A null from the classifier is an error
too, not an issue without a verdict.

**The list.** The command prints what it fetched and what matched, so the script can
see a full page, and also an issue the relaying agent left out. Run read-only against
the repo named in OS#567, the count agrees with GitHub's own search; the old form,
with 400 as its limit, now returns none of them.

**Buckets.** One switch on the recommended action. `gems` stays what callers had, a
view that crosses buckets, and `prioritize` is the bucket that was missing.

**Review.** One round. I had listed a failed baseline agent as an open thread; the
review showed that my reordering had made it worse, since a baseline that threw used
to lose the whole repo and now gave confident verdicts against a blank. It stops the
run now. A half of the worklist check also had no fixture of its own.

## What worked

- [tooling] Running the shipped file whole, with the tool's functions stubbed — it exercised the null-on-throw contract, which extracted functions would not have

## What didn't  (cost: trivial)

- [process][trivial] A guard on the `ERROR` verdict survived its mutant because the missing action already led to the same bucket → remedy: delete the redundant line, not the mutant
- [functional][minutes] I noticed a failed baseline went unreported and wrote it down as out of scope without checking what my own change did to it → remedy: before deferring a gap near the diff, run it on the old code and the new

## What was learned

- [tooling] In a Workflow script, never throw a check inside `parallel` or `pipeline` — the tool turns it into a null, so validate what they return instead → promote: memory

## Tools

- `tests/workflows/run_workflow.mjs` [NEW] — runs any workflow script with every agent stubbed

## Open threads

- none
