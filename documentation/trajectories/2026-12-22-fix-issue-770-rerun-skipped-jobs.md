---
date: 2026-12-22
repo: oversteward
branch: fix/issue-770-rerun-skipped-jobs
issues:
  - oversteward#770
session_kind: in-session-pickup
duration: "1h"
reviewer: PASS-WITH-FINDINGS findings=3 tokens=unknown
---

# Trajectory: ci_red rerun names the jobs a dispatch may start, and stops

## Context

OS#770: `ci_red.py rerun` starts a fresh run by `workflow_dispatch`. That is another event, so a job
whose `if:` kept it out of the red run can start, and the `green` verdict waits for the whole run. One
such job, about four hours long, held a repo's line shut.

## Trajectory

`rerun` now reads the red run's jobs before it writes anything. A skipped job is named and refused
unless `--allow-skipped-jobs` is given, and the refusal prints the quick path first: re-run the red
run's own failed jobs. Where the workflow, at the commit dispatched, declares a boolean input
`skip_<job>`, `rerun` passes it and that job is no reason to refuse. The name is derived from the job,
so no repo is written into the code.

`green` still needs the whole run (Nathan, 2026-11-21).

The review ran the first version on grantspider's real red runs, and it refused every one: a second job,
which only the schedule starts, is skipped on every pull request too. `rerun` now reads each job's `if:`
and leaves out a job that requires another event. The review also found that a run still unfinished read
as one that had skipped nothing; it is now refused.

## What worked

- [tooling] Reading the input from the workflow at the dispatched commit covers commits older than the input, where GitHub documents a 422.

## What didn't

- [tooling] [hours] The quick path existed all along and neither the help nor the sweep's documentation named it, so the slow verb was used first.

## What was learned

- [tooling] Before calling an exemption done, run it on the repo it was written for: the fixture held one skipped job, the real run two → promote: memory
- [tooling] A command that re-creates work under a different trigger must say what else that trigger starts → promote: none

## Tools

- `pytest`, `gh api`

## Open threads

- aigranthelper's `ci-heavy` is skipped on a PR into `staging` and starts on a dispatch, so a `rerun`
  there needs the flag until its workflow declares a `skip_ci_heavy` input.
