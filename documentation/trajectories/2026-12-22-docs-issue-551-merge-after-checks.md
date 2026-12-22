---
date: 2026-12-22
repo: oversteward
branch: docs/issue-551-merge-after-checks
issues:
  - oversteward#551
session_kind: in-session-pickup
duration: "1h"
reviewer: PASS-WITH-FINDINGS findings=7 tokens=unknown
---

# Trajectory: the dispatch playbook waits for the checks before it merges

## Context

OS#551: playbook step 16 told every agent to merge with `--auto`. GitHub holds such a merge only for
required checks, and no dispatch target that allows it has any, so it merged at once. One agent that
followed the step literally merged ahead of its checks.

## Trajectory

The issue asked for a branch: `--auto` where checks are required, a wait where they are not. Read live,
the one target that requires a check has auto-merge switched off, so the first path would be text no
agent ever follows. Step 16 now has one: wait for every check on the head, then merge that commit by its
SHA. Three exceptions stay, and only a repo's card can grant them: no check runs on its pull requests,
none runs on the paths a PR changes, or Nathan has ruled that its CI reports after the merge.

The same wording was in two cards, the skill, the PR workflow and OVERSTEWARD.md, so the test reads every
document, not only the playbook. Step 15 also told agents to use `gh pr edit --body`, which fails in these
repos; it now uses the REST call.

The review found the first draft too strict and too loose. It judged superseded runs, which GitHub keeps
in the list, so a green PR could read as failed. It gave a docs-only wphelper PR nothing to end its wait.
And the wphelper card still said not to wait at all. It also found that branch protection alone does not
show what a base requires: a ruleset can require a check too.

## What worked

- [tooling] A test over every document found six places besides the playbook's step that said the same thing.

## What didn't

- [process] [hours] The briefs carried the correction for eleven weeks while the playbook kept the instruction, and an agent that read only the playbook merged early.

## What was learned

- [process] When a brief keeps correcting a playbook step, change the step: the brief is not the control → promote: memory
- [tooling] `branches/<b>/protection` does not show rulesets; read `rules/branches/<b>` too before saying that nothing is required → promote: memory

## Tools

- `gh api` for branch protection, `pytest`

## Open threads

- The cards and the playbook reach the other repos and both Claude homes only at the next shared deploy.
