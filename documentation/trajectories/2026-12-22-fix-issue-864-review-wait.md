---
date: 2026-12-22
repo: oversteward
branch: fix/issue-864-review-wait
issues:
  - oversteward#864
  - oversteward#868
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=3 tokens=unknown
---

# Trajectory — A review wait ends on its own worktree's launch and nothing else

## Context

Dispatch agents invented their own review waits: a match on a process name, or a
done-file in the shared scratchpad. Another agent's reviewer satisfied the first
and an earlier run's file the second (OS#864, OS#868). Each time the capture
check ran on an empty capture, recorded a false blind round, and once removed
the reviewer's scratch copy while it worked. Telling agents to be careful had not
stopped it.

## Trajectory

One script now launches the reviewer and waits for it. The launch keeps a run
record inside the reviewed worktree, named by round and launch, holding the pid,
start time and boot of the launcher and of the reviewer, and finally the exit
code. The wait reads that record, and so does the capture check, which refuses
to call a round blind while it names a live process.

A bare pid was not enough. A restarted machine can give the same pid to another
process, and the night before this a restart had killed a reviewer and left an
empty capture. With the start time and boot beside the pid, that case reads as a
reviewer that died, so the check still reaches its blind round.

The record is created exclusively, so a launch cannot reuse an earlier one's.
That removed the need for a launch id inside it.

The change passed 1,000 lines with the agent cards included, so the mechanism is
its own PR and the cards adopt it in the next one. Until they do, a review
launched by hand leaves no record and is judged exactly as before.

The reviewer found that an I/O error after the reviewer had started printed "NOT
LAUNCHED", so a billed, complete review would have read as one that never ran,
and that a record of invalid bytes crashed the wait. It also found a test that
passed only because its environment lacked the variable it asserts, and a
reviewer's own environment always has that variable.

## What worked

- [design] Splitting the process table out as a directory the tests can fill — killed, reused, zombie and rebooted reviewers are four one-line fixtures, with nothing patched

## What didn't  (cost: small)

- [tooling][small] The mutant that removes the deadline made the suite hang rather than fail → remedy: the stub clock now refuses a sleep past the deadline, so the mutant dies on a named assertion

## What was learned

- [design] A pid names a process only together with its start time and the boot it ran under → promote: none
- [process] A wait needs a distinct answer for each way it can end: finished, died, directory gone, out of time → promote: none
- [functional] One handler around a whole operation reports a failure at its end as a failure to start; name each failure by how far the work got → promote: none

## Tools

- `scripts/review/review_run.py` [used] — launched and waited on this change's own review

## Open threads

- The agent cards, playbook and dispatch skill still show the old launch and wait until the next PR.
- Nothing yet refuses a hand-made endless wait at the Bash tool. That needs a hook, which only the operator registers.
