---
date: 2026-12-22
repo: oversteward
branch: fix/issue-349-sync-untracked
issues:
  - oversteward#349
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=4 tokens=unknown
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

The reviewer found that a failed `git status` still read as a clean tree, which I
had written down as an open thread. With a config that breaks only `status`, the
reset ran over an untracked file. A failed status is now could-not-look, exit 2.
It also found that git words the refusal differently when a directory holds the
untracked file, and that the dry-run guard had no test.

A skip now says how far behind origin it leaves the checkout, which needs no
state file.

## What worked

- [functional] Real git fixtures for the fast-forward cases — they measured git's refusal rather than a stub's idea of it

## What didn't  (cost: small)

- [tooling][trivial] The trunk-pull guard refused a heredoc whose body was docstring text naming the pull command → remedy: write such text with the file tool
- [process][small] A push chained to a heredoc holding the PR body was held 13 minutes on a prompt nobody could answer → remedy: write bodies with the file tool and push in a command of its own

## What was learned

- [design] A gate that decides from `git status` must pass the untracked mode explicitly, because user config can hide what it looks for → promote: none
- [design] A gate added in front of a destructive step owns the read it decides from: a failed read has to stop it too, however old the unchecked return code is → promote: none

## Tools

- `scripts/dev/sync_repos.py` [skipped] — the live sweep was not run; fixture repositories only

## Open threads

- Git overwrites ignored files on a fast-forward, and a failed fetch still reads as `current`. Both predate this change.
- Whether `uv.lock` is committed or ignored across the estate is Nathan's call, noted on the issue.
