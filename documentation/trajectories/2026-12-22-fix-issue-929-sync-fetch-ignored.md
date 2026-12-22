---
date: 2026-12-22
repo: oversteward
branch: fix/issue-929-sync-fetch-ignored
issues:
  - oversteward#929
session_kind: in-session-pickup
reviewer: PENDING
---

# Trajectory — The checkout sweep stops at a failed fetch and at an ignored file in the way

## Context

OS#349 left two open threads in `sync_repos.py`: a fetch that failed still read
as `already current`, and a fast-forward could replace an ignored file, because
git protects untracked files and not ignored ones (OS#929).

## Trajectory

The fetch's exit code is now read. A failure is its own outcome, `unfetched`,
decided before every other gate, since a skip quotes the behind count and that
count is stale too. A git command that outlives its timeout used to end the whole
sweep with a traceback; it is now a failed command, so a hung fetch is
`unfetched` as well.

For ignored files the tool makes its own check before it moves a branch. It lists
the paths the target adds and the ignored files on disk, and compares them in
three ways: the same path, an added file replacing a directory that holds an
ignored one, and an ignored file standing where an added path needs a directory.
The check sits inside both moves, so the unshallow path and the reset repair have
it too. The reset needed it as much as the fast-forward: the untracked-file gate
in front of it does not count ignored files.

Listing about 60,000 ignored files took a second in the two largest checkouts,
and the listing runs only when something is added, so no narrowing was built.

## What worked

- [functional] Asking how else git destroys the file, not only the same-path case — a file replacing a directory and the reverse both lose it, and each needed its own fixture
- [tooling] Mutating the decoding and the trailing-slash strip — both survived, and each survivor was a missing fixture rather than a bad mutant

## What didn't  (cost: small)

- [tooling][trivial] An edit script in a heredoc was refused because its text named a hard reset → remedy: make such edits with the file tools

## What was learned

- [design] A check added in front of a git move has to cover every move that writes the tree; git's own protection differs by file kind, not by command → promote: none

## Tools

- `scripts/dev/sync_repos.py --dry-run` [used] — ten checkouts, all current, exit 0

## Open threads

- `rev-list --left-right --count` failing after a good fetch still parses as 0 ahead, 0 behind, so it prints `already current`. A clone that tracks one branch and declares another as `primary_branch` would reach it.
- A dry run plans the move without the ignored-file check, as it already did for an untracked collision.
