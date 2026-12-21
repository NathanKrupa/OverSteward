---
date: 2026-12-21
repo: oversteward
branch: docs/estate-map-retire-ddg
issues:
  - grantspider#4543
session_kind: in-session-pickup
duration: "25min"
reviewer: PASS findings=0 tokens=38000
---

# Trajectory — estate map drops the retired DuckDuckGo paths from gs.website-resolution

## Context

GrantSpider retired its DuckDuckGo website resolver in three PRs (grantspider#4543, on Nathan's 2026-12-20 ruling on grantspider#2475). All three deletions reached GS `main` in the 2026-12-21 promote. `estate_map.py check` reads GS `origin/main`, so from that promote it reported the three deleted paths as missing until the map caught up. The issue had scheduled this map PR after slice 3; the slice-1 agent recommended landing it with the promote that carried the deletions, and that is what happened.

## Trajectory

The `gs.website-resolution` row lost its three claims (the connector and both lanes), and DDG was taken out of its purpose and its current-shape prose. One sentence records the retirement and points to grantspider#2475 for the replacement. The digest and the grantspider slice were re-rendered. The reviewer diffed the check's findings on master and on the branch: the only change is that the three `missing-path` findings are gone.

## What worked

- [process] Landing the map edit in the same hour as the promote that made the map wrong, so the sweep never carried the stale findings into a morning.
- [tooling] Diffing `estate_map.py check` findings between master and the branch isolates what an edit changed from the drift that predates it.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [tooling][trivial] `git switch -c` inside a `cd <worktree> && …` compound was refused by the main-worktree guard, which judges the command before the `cd` runs → remedy: keep the session branch and push it under the `docs/` name.

## What was learned

- [design] The row's current-shape figure ("51 modules, 19,978 lines") is a dated measurement naming its commit; it stays true as history but is now stale. A map-maintenance pass, not this edit, re-measures it. → promote: none
