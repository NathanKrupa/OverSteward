---
date: 2026-12-14
repo: oversteward
branch: fix/railway-cron-readback-retry
issues: []
session_kind: in-session-pickup
duration: "1 session"
reviewer: PASS-WITH-FINDINGS findings=1 tokens=unknown
---

# Trajectory — let the cron read-back settle before calling a mismatch

## Context

The first live `--repo` provision failed its read-back: `source.repo` came back empty right after
the commit answered. A re-read seconds later showed the source, the deploy keys and all three
variables exactly as committed, and Railway was already building the service from the repo. The
check that caught it had been added in the same day's review; the race was Railway's, not the
plan's.

## Trajectory

The read-back now re-reads up to six times, five seconds apart, before refusing; a read-back
that never matches is still refused, with the last mismatch's message. The pause goes through an
injected `sleep`, so the tests run instantly and count the pauses. The test fake gained
`stale_reads`, which returns the committed service without its source for the first reads after a
commit, the shape Railway showed. Review found the first version of the fixture dropped the whole
service instead, so a retry limited to an absent service would have passed it.

## What worked

- [process] Adding the `sleep` seam first and watching the stale-read test fail on `VerifyError` before writing the retry — the first red was only a `TypeError` on the missing seam, which proves nothing.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [functional][minutes] The live provision reported failure on a service that was correctly provisioned → remedy: none; the read-back now waits for Railway to settle.

## What was learned

- [functional] Railway's `environmentPatchCommit` answers before a repo source is attached; a read-back immediately after can show the service without its source → promote: none.
