---
date: 2026-12-22
repo: oversteward
branch: fix/issue-955-new-session-base-and-at
issues:
  - oversteward#955
session_kind: in-session-pickup
duration: "30min"
reviewer: PASS findings=0 tokens=unknown
---

# Trajectory: new-session.sh falls back to origin/main, and refuses the name @

## Context

OS#955, two failures in the script that makes a session's worktree. With neither `origin/staging` nor
`origin/HEAD` it exited 1 and printed nothing. The name `@` failed inside git and left the branch
`session/@` behind.

## Trajectory

The script already named `origin/main` as its last resort, but `set -e` and `pipefail` ended it on the
line before, where `git symbolic-ref` exits 1 for an absent ref. That line may now fail. `@`, and any
name whose last part is `@`, is refused before anything is made; `@x`, `x@` and `@/x` still work.

## What worked

- [process] Running the old script against each new test first showed which ones were already true and only pin the order of the three bases.

## What didn't

- [process] [minutes] The first fixture deleted the remote's current branch, which git refuses, so its test was red for the wrong reason until the remote's HEAD was moved first.

## What was learned

- [tooling] Under `set -euo pipefail`, a `${x:-default}` after `x="$(cmd | …)"` is dead code when `cmd` can exit non-zero → promote: memory

## Tools

- `pytest`, git 2.43

## Open threads

- The other repos' copies of the script get this at the next sow.
