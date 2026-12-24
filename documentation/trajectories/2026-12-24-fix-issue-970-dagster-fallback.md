---
date: 2026-12-24
repo: oversteward
branch: fix/issue-970-dagster-fallback
issues:
  - oversteward#970
session_kind: in-session-pickup
reviewer: PASS findings=0 tokens=unknown
duration: "45min"
---

# Trajectory — the stage-health sweep retries in production when Dagster's database is out of reach

## Context

`grantspider dq health` now also reads live schedule state from Dagster's own
database (GS#3138). The laptop holds no settings for that database, so once the
change reached `main` every local sweep exited 1, and the sweep's production
retry knew only the main database's error lines (OS#970).

## Trajectory

The producer's error strings were read from its source on `origin/main` before
the tests were written. Three lines now retry: the two connection classes and
the settings-absent line. The two that are answers, not transport failures, do
not. The lines are matched whole, as before, so a line the producer adds later
is reported and not retried.

A live sweep from the branch then answered through `railway ssh` with exit 0.

## What worked

- [functional] Matching whole error lines, so a mutant that retried on any `dagster unreadable` line was caught by the two cases that must not retry.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [process][hours] The issue was filed before the producer's change was promoted, but the promote went first, so the sweep was blind until this landed → remedy: treat a reader's fix as a precondition of the promote that needs it.

## What was learned

- [design] A producer that starts reading a second database adds a second way for its readers to be cut off; the reader's list of retryable errors is part of that contract. → promote: none
