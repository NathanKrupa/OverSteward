---
date: 2026-12-22
repo: oversteward
branch: docs/issue-144-primary-untouched
issues:
  - oversteward#144
  - oversteward#77
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=1 tokens=unknown
duration: "15min"
---

# Trajectory — /dispatch checks the primary checkout after every run

## Context

The shared venv's editable install names the primary checkout, so an agent's tools
can write there without the agent running a git command. Most of what the two
issues asked for has since landed in the playbook; the check after the run had not.

## Trajectory

Preflight now records the primary's commit, branch, `git status` and a hash of its
uncommitted edits, and the return step compares them and counts commits the upstream
lacks. The issue asked for HEAD equal to the upstream; a primary that is merely
behind is normal, so only commits ahead are a finding. The step reports and never restores, because a change found there
may be another session's, or the only copy of the agent's work.

## What worked

- [process] Checking each acceptance item against the present playbook first, which left one step to write instead of five.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [process][trivial] A plain "is the tree clean" check, as first asked for, would fail on every run here, since the primary carries untracked files of Nathan's → remedy: compare with the state before the run.
- [design][minutes] The first record held only the branch and the status entries, and the review showed three changes it missed: an edit to a file already modified, a new file in an untracked directory, and a commit already pushed → remedy: list every untracked path, hash the edits, record HEAD.
- [process][minutes] The `mkdir` the review asked for named the scratch directory without its trailing slash, which `tests/test_agent_cards.py` forbids, and CI found it → remedy: after a prose fix, run the card tests; this commit had its own review round.

## What was learned

- [design] A check that a run changed nothing needs the state from before the run, not an ideal state → promote: none

## Tools

- git status, git rev-list [used] — both new commands were run on the primary as written, read-only

## Open threads

- The comparison cannot see an already untracked file being overwritten, or a write to an ignored one; the step says so.
