---
date: 2026-12-22
repo: oversteward
branch: fix/issue-555-out-of-home-databases
issues:
  - oversteward#555
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=4 tokens=unknown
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
`_lock`, so tearing down a worktree named `lock` dropped it. A database now belongs to
a worktree when its name is exactly what that worktree derives on the repo's own
stem, or when no other live worktree matches it. The doctor cannot know a second
stem, so there a name two live worktrees match is left standing and said aloud. What
it does know is that no stem is the bare word `test`, so a worktree named `research`
no longer takes `test_research`, the primary checkout's own bench.

A worktree outside the home that made its database before this change still uses
the bare name. Nothing claims that name now, so teardown leaves it; `sweep` keeps
it, and says why, while the tree stands, and calls it an orphan afterwards.

## What worked

- [design] Asking what each other live worktree claims, rather than tightening the suffix: the database list alone cannot tell `lock` from `ci-lock`.
- [process] Every test drops databases from a scripted docker, never this machine's.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [design][hours] The first rule gave a contested name to the longest match, and the reviewer showed it wrong in both directions: `test-lock` matches more of `repo_test_lock` than `lock`, its owner, does → remedy: settle on what is known exactly, and leave the rest rather than rank guesses.
- [design][minutes] The first draft kept the former name in `sweep` but not in `teardown`, so a home worktree whose name ends the former name would still have dropped it → remedy: list every verb that destroys before calling a keep rule done.

## What was learned

- [design] A tiebreak between two matches is still a guess; before a drop, a tie should stop it → promote: none

## Tools

- scripts/dev/worktree_doctor.py sweep [used] — report only, to see whether a named out-of-home worktree had a database

## Open threads

- `/home/natha/grantspider-crawl` stands outside the home. A report-only sweep found no database under its name, so the change costs it nothing; one it makes later carries the digest.
- Two home worktrees whose names differ only in punctuation still fold to one database name. While both stand, neither teardown drops it.
- A second stem of three words or more whose tail is a worktree's whole name (`test_big_research`, `research`) is still read as that worktree's. No such stem exists today; the docstring says so.
- The pair reaches other repos by sow; until then a doctor run from OverSteward over a repo with an older `worktree_db.py` leaves an out-of-home database standing rather than dropping it.
