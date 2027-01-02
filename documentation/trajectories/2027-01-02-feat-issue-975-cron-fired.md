---
date: 2027-01-02
repo: oversteward
branch: feat/issue-975-cron-fired
issues:
  - oversteward#975
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=4 tokens=unknown (harness: 13,203 output, 113,602 cache-write)
---

# Trajectory — The liveness sweep reads whether each cron fired, from its own log

## Context

A cron that stops firing keeps its last `SUCCESS`, so the liveness sweep read a dead
schedule as completed (OS#975). Sentry's cron monitors are mostly disabled by the plan,
and a `heartbeats` entry needs the job to print a special row. Railway's own stamp on
each log line answers the question for every cron, with nothing declared.

## Trajectory

**Measured before designing.** Counting Railway's `Starting Container` lines settled
three constants. About 1,170 runs started at most 5 minutes late, so the grace is 15. A
run that prints nothing still leaves that line, so a silent job reads as fired. The one
log old enough to show it held 30 days of lines, so an empty log says nothing about a
run due longer ago than that.

**The schedule comes from `railway status`.** `railway service list` does not carry it.
A payload without the field is refused, because read as "no schedules" it would turn
every cron into a service nobody judges.

**Three outcomes beside fired and not fired.** A cron deployed since its last due time
is awaiting its first run. One whose previous run has overrun is still running, unless it
has been silent for a whole further period: Railway skips runs behind a stuck one, which
is a dead schedule in its own right. One last due before the oldest log Railway keeps is
named as not judged.

**The first shape touched 14 files.** `sweep` had gained a second reader, so every
existing test that called it had to pass one. Making the default reader return the
schedule with the service state removed three test edits and a parameter.

**Review found one defect.** A scheduled service that was never deployed has no log to
read, and asking for one aborted the whole sweep, hiding every other finding. It is a
finding from its state already, so its log is no longer asked for. The review also showed
that the sweep's default readers could be unplugged with every test green.

## What worked

- [design] Put the clock forward on a live sweep — at +26 hours 14 of 17 crons turned into findings, and at +31 days all 17, which fixtures alone could not show.
- [functional] Compared the due-time arithmetic with Railway's own `nextCronRunAt` — 17 of 17 agreed, an independent check on the parser.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [tooling][minutes] Recovered a blocked command's text from the session transcript by matching a phrase in it, and matched the recovering command itself, which then ran itself in a loop — the phrase was in both → remedy: take the first match, and read an extracted script before running it.
- [design][minutes] Added a second injected reader to `sweep` and broke 30 existing tests, which had begun calling the real CLI — a new default dependency reaches every caller → remedy: extend what the existing reader returns before adding a reader beside it.

- [design][minutes] Tested `sweep` only through injected readers, so nothing proved the real ones were wired in — swapping the default reader back would have judged no cron under a clean headline → remedy: one test on the defaults, with a stand-in CLI on `PATH`.

## What was learned

- [design] When one more fact about a subject is needed, have its existing reader return it — a parallel reader makes every caller and test supply both → promote: none
- [functional] Before treating an empty log as proof that nothing ran, measure how long the source keeps its lines — past that age, empty and never are the same answer → promote: memory

## Tools

- `railway status --json` [used] — the only CLI read that carries cron schedules
- `railway logs <deployment> --deployment --json` [used] — the stamp on each line

## Open threads

- The Sentry sweep's `UNWATCHED` line is unchanged: three of the six disabled monitors name no Railway cron service, so it cannot truthfully say their schedules are read here.
