---
date: 2026-12-14
repo: oversteward
branch: fix/heartbeat-fresh-deploy
issues: []
session_kind: in-session-pickup
duration: "1 session"
reviewer: PASS-WITH-FINDINGS findings=2 tokens=79393
---

# Trajectory — a cron redeployed since its last tick is awaiting its first run, not dead

## Context

The heartbeat check (#878) reads the latest deployment's log. Minutes after it merged, a threepio
merge redeployed the send-cap cron, and the sweep from the primary checkout reported `NO ROW`: the
new deployment had not reached its next hourly tick. Every merge to the cron's repo would have
raised the alarm for up to an hour.

## Trajectory

The sweep now reads each service's latest deployment creation time from the service list it
already fetches. With no row in the log, a deployment younger than the heartbeat's maximum age
reads healthy as "deployment N min old, no run yet". An older deployment, one of unknown age, or
one stamped more than five minutes in the future is still `NO ROW`. The live sweep went from
`NO ROW` to that line on the same deployment. Seven mutants: six killed. The survivor was a
redundant `Z` replace that Python 3.11's `fromisoformat` makes dead, and it was removed.

Round 1 returned BLOCK. The module docstring, `HeartbeatState`'s docstring and the test module's
ABOUTME still called a log without the row a finding; they now state the deployment-age grace.
The grace also covered a fresh deployment that had CRASHED or FAILED, printing "no run yet" under
its DOWN line; it now applies only to a running, completed or in-flight deployment. Neither edge
of the window had a fixture, and fixtures now sit at both edges.

## What worked

- [process] Running the sweep from the primary checkout straight after the merge: the false alarm surfaced in minutes, not at the next morning sweep.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [design][minutes] The heartbeat was designed and reviewed against a deployment that had already run, so a fresh deploy's empty log never appeared in any fixture → remedy: give each log-reading check a fixture for the first minutes after a deploy.

## What was learned

- [functional] Railway starts a fresh log with every deployment, so a log-reading check must know the deployment's age → promote: none.
