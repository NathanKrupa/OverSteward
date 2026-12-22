---
date: 2026-12-22
repo: oversteward
branch: fix/issue-941-unwatched-monitors
issues:
  - oversteward#941
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=5 tokens=unknown (harness: 98844 cache-write, 529536 cache-read, 9771 output)
---

# Trajectory — A disabled cron monitor is an unwatched job, not a red sweep

## Context

Since OS#934 the Sentry sweep exits 1 while check-ins are refused. A disabled
monitor refuses every check-in for as long as it exists, and the plan has fewer
monitor seats than the estate has jobs, so the sweep would have stayed red for good
(OS#941).

## Trajectory

**Shapes first, again.** A read-only probe showed two things the issue did not say.
Grouping the outcome counts by project returns totals and no daily counts, so the
one request the sweep already makes could not be widened; filtering by a project's id
does return them. And the monitor list gives each monitor's project id, so no extra
lookup is needed.

**The rule.** For each project with a disabled monitor, its `invalid_monitor` counts
are taken off the organization's, day by day and by date. The rest is judged exactly
as before. Taking counts off, rather than adding up the known projects, means a
refusal from a project the sweep does not know of stays in the judgement.

**Two reads, one race.** The project's counts are read before the organization's, so a
check-in refused in between counts as unexplained and errs towards red. The other way
round would have hidden one.

**Nothing says "none refused" on its own.** The check-in line now carries the number it
left out, since "none refused" over a thousand explained refusals would be false.

## What worked

- [functional] Probing the grouped and the filtered request side by side before designing — the grouped one silently drops the daily series, and the first design depended on it
- [process] Adding the plain model first and the behaviour after — the new tests then went red on their own assertions rather than on an import

## What didn't  (cost: trivial)

- [process][trivial] My mutants tested each condition the change adds, but not each part of a condition, nor a second project or page; the reviewer's found five gaps there → remedy: one mutant per element of a tuple comparison, and a fixture with two of whatever a loop runs over
- [process][trivial] One mutant survived: the discount printed on the errors line too, and no test looked at that line → remedy: when a value is attached to one of several rows, assert it is absent from the others

## What was learned

- [functional] An alarm that a standing condition keeps raised needs that condition named beside it, on every run, before it is taken out of the exit code → promote: none

## Tools

- none beyond the usual gates

## Open threads

- The live sweep also shows check-ins refused as `over_quota` in a project whose only monitor is disabled. If Sentry words a missing seat that way as well, those refusals will not end when the error quota resets, and the sweep stays red on them. OS#941 says quota refusals still exit 1, so nothing here discounts them.
