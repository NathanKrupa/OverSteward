---
date: 2026-12-22
repo: oversteward
branch: feat/issue-573-with-ancestors
issues:
  - oversteward#573
session_kind: in-session-pickup
reviewer: PASS findings=0 tokens=90000
duration: "60min"
---

# Trajectory — cleanup-merged walks a stack from its last PR

## Context

The rule is that a stack is cleaned up by its last PR to merge, and the session had
to know the ancestors and run the command once for each (OS#573).

## Trajectory

A merged child's `baseRefName` names only the trunk GitHub retargeted it to, so the
parent is not on the PR itself. Its timeline still holds it: reading real merged
stacks back showed an automatic base change whose `oldBase` is the parent's head
branch, and a manual base change carries the previous name as well. The command
reads both, finds the merged PR whose head was that branch, and repeats from there.

The whole stack is found before anything is removed, so a timeline that cannot be
read leaves every worktree standing. After that each ancestor gets the unchanged
sequence, latest base first, up to the first that does not exit 0; the ones not
reached are named on the last line.

The same edit replaces the "verified by hand" sentence about
`delete_branch_on_merge` in the doctrine, now that OS#510 measures it.

## What worked

- [design] Measuring what GitHub records on real merged stacks before writing the query — the obvious field, the base name, would have found nothing.
- [design] Finding the ancestors first and removing second, so could-not-look is still free.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [design][minutes] The rule "a trunk is nobody's parent" knew three ways to be a trunk, and a repo with a second trunk needs a fourth; the reviewer showed the walk taking `staging` for a parent and deleting it → remedy: GitHub's protected branches count as trunks, in the walk and in the plain command.
- [design][minutes] An ancestor that merged into its parent's branch could never be cleaned, because its base was gone → remedy: prove it on the trunk the stack landed on.
- [tooling][minutes] A mutation run under `timeout` was killed with a mutant still applied, and `git status` could not show it among uncommitted edits → remedy: check every mutant's original text is present after a killed run, and give the run no deadline shorter than its work.

## What was learned

- [tooling] A runner that restores in a `finally` does not restore when it is terminated; a killed mutation run has to be treated as a dirty tree → promote: none

## Tools

- gh api graphql [used] — read-only timeline reads

## Open threads

- Repos whose doctor predates the verb still run OverSteward's copy (OS#572).
