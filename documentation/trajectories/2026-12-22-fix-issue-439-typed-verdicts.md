---
date: 2026-12-22
repo: oversteward
branch: fix/issue-439-typed-verdicts
issues:
  - oversteward#439
  - oversteward#500
session_kind: in-session-pickup
---

# Trajectory — A promotion has to commit to something, and a crash is not a goodbye

## Context

`kaizen resolve` documented a rule it did not apply (OS#439). The session registry said
nothing had been running after a crash that took five sessions (OS#500). Both still
reproduced at master.

## Trajectory

**Kaizen (OS#439).** The issue said to leave the rule as prose if no checkable form
exists that is not a rubber stamp. One does. `mechanism:` must name a file that exists
and that something runs, so a document or the word "hook" is refused. `budget:` is
enforced by the queue: pull requests whose notes are dated after the verdict are counted,
and a spent budget puts the cluster back. What stays a judgement is whether the named
file acts on this lesson. The note names it, so a reader can check.

The first design asked the caller for the current count and compared counts. The report
covers a sliding 60 days, so its count can fall while a lesson keeps recurring, and such a
budget might never be spent.

**Session registry (OS#500).** Three or more sessions that end within five seconds, none
by a person's choice, read as a crash and are offered. The incident's five ended within
two seconds, not one. The count is taken over every end in the log: counted over latest
rows only, resuming one session of three would have hidden the other two.

In the real registry, 115 of 2,784 ends over three months fall in such a burst, some of
them headless runs that finished together. The 24-hour window keeps old ones out.

## What worked

- [design] Asking what each count is taken over, before writing it — it changed the budget and the burst, and both first versions would have passed their simplest test

## What didn't  (cost: trivial)

- [tooling][trivial] An end stamped without a time zone would have crashed the one command meant for after a crash → remedy: such an end joins no burst, with a fixture

## What was learned

- [design] A threshold over a sliding window can fall while the thing it counts keeps happening; count events after a date instead → promote: memory

## Open threads

- Three headless runs that finish within five seconds also read as a crash. The rows are labelled, and `--dry-run` shows the plan first.
- Verdicts recorded before this change stay final, whatever their notes promised.
