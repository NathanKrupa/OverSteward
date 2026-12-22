---
date: 2026-12-22
repo: oversteward
branch: fix/issue-439-typed-verdicts
issues:
  - oversteward#439
  - oversteward#500
session_kind: in-session-pickup
reviewer: PASS findings=0 tokens=75000 (round 2; harness: 6,972 output, 86,310 cache-write. Round 1: BLOCK findings=4 tokens=110000; harness: 11,675 output, 125,344 cache-write)
---

# Trajectory — A promotion has to commit to something, and a crash is not a goodbye

## Context

`kaizen resolve` documented a rule it did not apply (OS#439). The session registry said
nothing had been running after a crash that took five sessions (OS#500). Both still
reproduced at master.

## Trajectory

**Kaizen (OS#439).** The issue said to leave the rule as prose if no checkable form
exists that is not a rubber stamp. One does. `mechanism:` must name an existing script,
test, workflow or gate config, so a document, a data file or the word "hook" is refused.
`budget:` is enforced by the queue: notes dated after the verdict are counted, and a spent
budget puts the cluster back. What stays a judgement is whether the named file acts on
this lesson. The note names it, so a reader can check.

The first design asked the caller for the current count and compared counts. The report
covers a sliding 60 days, so its count can fall while a lesson keeps recurring, and such a
budget might never be spent.

**Session registry (OS#500).** Three or more sessions that end within five seconds, none
by a person's choice, read as a crash and are offered, with any other that ended within 15
seconds of them. In the incident four ended within 2.1 seconds and the fifth 12.7 seconds
later. The count is taken over every end in the log: counted over latest
rows only, resuming one session of three would have hidden the other two.

In the real registry, 198 of 2,889 unchosen ends over three months read as a crash, some
of them headless runs that finished together. Without the 15-second reach it is 188, and
one flat 15-second window would take 232. The 24-hour window keeps old ones out.

**The review blocked the first version, rightly.** It counted recurrences by pull request,
and almost no note names one now, so a budget could hardly ever be spent. On the live
report, seven of twelve clusters have a note later than 2026-12-01: with a budget of one
set on that day, none re-opened before the fix and all seven do after it. It also missed
the incident's fifth session, because this note claimed a two-second spread that the
registry does not show.

## What worked

- [design] Asking what each count is taken over, before writing it — it changed the budget and the burst, and both first versions would have passed their simplest test

## What didn't  (cost: minutes)

- [functional][minutes] The budget's fixtures all named a pull request, and real notes leave it out → remedy: count by repo and day when there is none, checked against the live report
- [functional][minutes] The incident's spread was stated wrongly, and nothing had checked it against the registry → remedy: the real offsets are a fixture
- [tooling][trivial] An end stamped without a time zone would have crashed the one command meant for after a crash → remedy: such an end joins no burst, with a fixture

## What was learned

- [design] Before a gate counts a field, measure how often real rows carry it: one null-valued field made this gate unable to fire → promote: memory
- [design] A threshold over a sliding window can fall while the thing it counts keeps happening; count events after a date instead → promote: memory

## Open threads

- Notes that name no pull request count once per repo and day. Fiscus would have to report the note's file name to do better.
- Three headless runs that finish within five seconds also read as a crash. The rows are labelled, and `--dry-run` shows the plan first.
- Verdicts recorded before this change stay final, whatever their notes promised.
