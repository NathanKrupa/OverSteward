---
date: 2026-12-12
repo: oversteward
branch: session/dream-roadmap-2026-12-12
issues: []
session_kind: dream-cycle
duration: 40min
reviewer: PASS-WITH-FINDINGS findings=1 tokens=unknown
---

# Trajectory — roadmap reconciliation §3.25 (dream cycle, 2026-12-12)

## Context

The dream cycle's roadmap probe found `documentation/ROADMAP.md` stale: its
stamp was 2026-11-25, 17 days old, with 15 merges on master since. This PR adds
§3.25, covering 11-25 to 12-12, and bumps the stamp. Docs only.

## Trajectory

The probe's packet lists OverSteward's own merges, issues and PRs. GS and AG
promotes are not in the packet, so they were read from `gh pr list --base main`
on each repo since 11-25. Each promote is named by its title, not itemised.
Rows in the watch-list were checked one at a time with `gh issue view`. That
check found two corrections to §3.24: AG#2952 closed, and OS#817 and OS#825
closed. One intent from the 12-10/12-11 session was flagged rather than filed:
a retry-after mark for GS's website find-pull. A search of GS issues found only
GS#3549, which covers the same shape for the verify pull.

## What worked

- [process] Checked every watch-list row against `gh issue view` while drafting, not afterwards — two §3.24 rows had changed state, and they became corrections instead of being carried forward.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [tooling][minutes] The packet covers only OverSteward, so the GS and AG half of the section needed separate `gh` reads → remedy: none; the reads are cheap, and promote titles carry enough to name each one.
- [process][minutes] The section's promote totals (nine GS, six AG) were written before the list was finished and never recounted; the list held eleven and seven, and the reviewer caught it → remedy: count a list's entries after it is final, never state a total first.

## What was learned

- [process] A reconciliation that names cross-repo promotes should name each one by number and title alone unless its contents were read — a title is evidence of what was promoted, and an itemised list from memory is not → promote: none.

## Tools

- `scripts/dream.py roadmap probe|packet` [used] — staleness verdict and the reconciliation packet
- `gh pr list --base main --search merged:>=` [used] — GS and AG promotes since the stamp

## Open threads

- The find-pull retry-after mark is flagged in §3.25 as unfiled intent, for the waking session to file or drop.
