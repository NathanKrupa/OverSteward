---
date: 2026-12-22
repo: oversteward
branch: fix/issue-555-out-of-home-databases
issues:
  - oversteward#555
session_kind: in-session-pickup
duration: "70min"
---

# Trajectory — a worktree owns its own bench databases and no other tree's

## Context

A linked worktree's test database was named by the worktree's directory name. That
is unique only among the trees in one directory, so two worktrees of one name in
two scratchpads shared a database, and tearing one down dropped the other's (OS#555).

## Trajectory

`worktree_db.py` now adds a digest of the path to the name of any worktree outside
the checkout's `.claude/worktrees/`, and `owned_suffixes` says which endings a tree
may claim. The doctor asks it and derives none itself, so the rule has one source.
A tree outside the home never claims its bare name.

The same over-claim existed inside the home. `ci-lock`'s database ends with
`_lock`, so tearing down a worktree named `lock` dropped it. Each name now goes to
the live worktree that accounts for the most of it.

A worktree outside the home that made its database before this change still uses
the bare name. Nothing claims that name now, so teardown leaves it; `sweep` keeps
it, and says why, while the tree stands, and calls it an orphan afterwards.

## What worked

- [design] Asking what each other live worktree claims, rather than tightening the suffix: the database list alone cannot tell `lock` from `ci-lock`.
- [process] Every test drops databases from a scripted docker, never this machine's.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [design][minutes] The first draft kept the former name in `sweep` but not in `teardown`, so a home worktree whose name ends the former name would still have dropped it → remedy: list every verb that destroys before calling a keep rule done.

## What was learned

- [design] An ownership test by suffix needs every other claimant in hand, because one suffix can end another → promote: none

## Tools

- scripts/dev/worktree_doctor.py sweep [used] — report only, to see whether a named out-of-home worktree had a database

## Open threads

- `/home/natha/grantspider-crawl` stands outside the home. A report-only sweep found no database under its name, so the change costs it nothing; one it makes later carries the digest.
- Two home worktrees whose names differ only in punctuation still fold to one database name.
- The pair reaches other repos by sow; until then a doctor run from OverSteward over a repo with an older `worktree_db.py` leaves an out-of-home database standing rather than dropping it.
