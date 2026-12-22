---
date: 2026-12-22
repo: oversteward
branch: docs/issue-144-primary-untouched
issues:
  - oversteward#144
  - oversteward#77
session_kind: in-session-pickup
duration: "15min"
---

# Trajectory — /dispatch checks the primary checkout after every run

## Context

The shared venv's editable install names the primary checkout, so an agent's tools
can write there without the agent running a git command. Most of what the two
issues asked for has since landed in the playbook; the check after the run had not.

## Trajectory

Preflight now records the primary's branch and `git status`, and the return step
compares them and counts commits the upstream lacks. The issue asked for HEAD equal
to the upstream; a primary that is merely behind is normal, so only commits ahead
are a finding. The step reports and never restores, because a change found there
may be another session's, or the only copy of the agent's work.

## What worked

- [process] Checking each acceptance item against the present playbook first, which left one step to write instead of five.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [process][trivial] A plain "is the tree clean" check, as first asked for, would fail on every run here, since the primary carries untracked files of Nathan's → remedy: compare with the state before the run.

## What was learned

- [design] A check that a run changed nothing needs the state from before the run, not an ideal state → promote: none

## Tools

- git status, git rev-list [used] — both new commands were run on the primary as written, read-only

## Open threads

- none
