---
date: 2026-12-14
repo: oversteward
branch: feat/liveness-heartbeat
issues: []
session_kind: in-session-pickup
duration: "1 session"
---

# Trajectory — liveness heartbeats for crons that must print a fresh row

## Context

The liveness sweep judges each Railway service by its deployment state, and a cron that stops
firing keeps its last `SUCCESS`, so a dead schedule read as healthy. threepio's hourly send-cap
cron prints a `send-cap run ` row as the last line of every run; the sweep needed to judge that
row, and the 3p project was not in the sweep at all.

## Trajectory

A context's `railway:` block may now declare `heartbeats` (service, row prefix, maximum age, and
verdicts that mean "ran but blind"). The sweep reads that service's latest deployment log by id
and judges the newest row by its own `ts=`: `MISSING`, `NO ROW`, `BAD ROW`, `STALE` or `VERDICT`
beside DOWN; a healthy heartbeat prints its row's age. threepio joined the registry with its
project id and the send-cap heartbeat. Every alarm was forced red against the live project (a
1-minute maximum age, a prefix no row carries, a service that does not exist, `over` as a bad
verdict) before the sweep was trusted green.

## What worked

- [process] Forcing each alarm red against the live project, not only fixtures: the live log shape (JSON lines, newest last, a run's per-day lines before the row) is what the reader had to survive.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [design][minutes] The sweep had a second reader, the nightly Estate Brief, which took only service findings: a stopped heartbeat was measured and dropped from Nathan's read-aloud view. The review found it; the brief now names every heartbeat finding → remedy: grep every caller of a report before adding a field to it.
- [functional][minutes] A row stamped in the future, or carrying no `verdict=`, read as a healthy heartbeat (the review again). Both are now `BAD ROW`, with five minutes allowed for clock skew → remedy: none beyond the pins.
- [tooling][trivial] Two apostrophes in a single-quoted estate-map string broke the YAML parse → remedy: none; the render refused loudly.

## What was learned

- [functional] `railway logs --service <cron>` prints nothing for a cron's runs, while `railway logs <deployment-id> --deployment --json` returns them → promote: memory.
