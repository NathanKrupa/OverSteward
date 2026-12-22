---
date: 2026-12-22
repo: oversteward
branch: fix/issue-430-liveness-new-deploys
issues:
  - oversteward#430
  - oversteward#431
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=3 tokens=100000 (harness: 10,897 output, 133,142 cache-write)
---

# Trajectory — A failed deploy reads as down, and a page comparison says why

## Context

Two tools gave a true answer and left out the part that mattered. The liveness sweep
read the deployment that is serving, so a failed promote looked healthy (OS#430). The
page judge kept who won and threw away why (OS#431). Both still reproduced at master.

## Trajectory

**Liveness (OS#430).** `railway service list` describes the serving deployment. Each
service's deployment list is now read as well, and the newest deployment that was run
after the serving one can override a sound service: failed is down, building is in flight
and no finding. A service that is already down stays down while its fix builds.

The cost is one call per service, 28 more today, eight at a time. The deployment lists
alone took 2.6 s that way and 18.3 s one by one. The whole sweep, timed twice each way on
a busy machine, went from 5.5 and 6.0 s to 6.9 and 7.8 s.

What a failed deploy looks like in the real answer is inferred, from the statuses the
sweep already knew and one old `FAILED` entry in a list. No deploy was failing while this
was built. On all 28 services the list was newest first, with the serving deployment at
the top.

**Page judge (OS#431).** Each reason goes to the JSON with the page shown first, because
a reason that says "the first page" means the order shown, not the pair's order.

## What worked

- [process] Measuring all 28 real services before designing — it settled the page size, the ordering and the thread count, and showed `REMOVED` entries fill every list

## What didn't  (cost: trivial)

- [tooling][trivial] Giving the sweep a new reader with a live default made seven older tests call Railway → remedy: they inject one now
- [tooling][trivial] Two mutants survived the first pass: the cut at the serving deployment, and a finished one-shot overridden by a deploy that came up → remedy: one assertion each
- [functional][trivial] The review found three live lines no test measured: the per-project commit count, the number of deployments read, and `NEEDS_APPROVAL` → remedy: one assertion each, and each of its four mutants now fails a test
- [process][trivial] Four issues were built as one change of about 1,300 lines → remedy: split before review, with OS#439 and OS#500 in the next pull request

## What was learned

- [design] A reader added with a live default turns every older caller's test into a live call; look for the callers when adding one → promote: memory

## Open threads

- The first promote after this lands is its first real test: the sweep should name the services in flight, then one commit for each project.
