---
date: 2026-12-22
repo: oversteward
branch: fix/issue-349-sync-untracked
issues:
  - oversteward#349
session_kind: in-session-pickup
---

# Trajectory — Untracked files ride the nightly fast-forward and stop only the reset repair

## Context

The nightly checkout sweep counted an untracked file as a dirty tree, so one
stray file froze a checkout out of the sweep for good (OS#349). Every such skip
printed the same line on day 1 and day 300.

## Trajectory

The count split in two: tracked changes block every action as before, untracked
files block only the reset repair. A fast-forward is safe over an untracked file
because git refuses to overwrite one; a hard reset is not, so that plan becomes
a skip.

A refused fast-forward used to print as `ff` with a failure in the note and exit
0. A collision is now its own outcome, `collision`, any other refusal is
`failed`, and both exit 1. The collision is read from git's refusal text, so git
is run under `LC_ALL=C`.

`status.showUntrackedFiles=no` in a developer's config would have hidden
untracked files from the new reset gate, so the mode is passed explicitly.

A skip now says how far behind origin it leaves the checkout, which needs no
state file.

## What worked

- [functional] Real git fixtures for the fast-forward cases — they measured git's refusal rather than a stub's idea of it

## What didn't  (cost: trivial)

- [tooling][trivial] The trunk-pull guard refused a heredoc whose body was docstring text naming the pull command → remedy: write such text with the file tool

## What was learned

- [design] A gate that decides from `git status` must pass the untracked mode explicitly, because user config can hide what it looks for → promote: none

## Tools

- `scripts/dev/sync_repos.py` [skipped] — the live sweep was not run; fixture repositories only

## Open threads

- A failed `git status` still reads as a clean tree, and git overwrites ignored files on a fast-forward. Both predate this change.
- Whether `uv.lock` is committed or ignored across the estate is Nathan's call, noted on the issue.
