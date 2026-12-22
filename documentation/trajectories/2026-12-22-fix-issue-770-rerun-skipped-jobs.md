---
date: 2026-12-22
repo: oversteward
branch: fix/issue-770-rerun-skipped-jobs
issues:
  - oversteward#770
session_kind: in-session-pickup
duration: "1h"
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

## What worked

- [tooling] Reading the input from the workflow at the dispatched commit covers commits older than the input, where GitHub documents a 422.

## What didn't

- [tooling] [hours] The quick path existed all along and neither the help nor the sweep's documentation named it, so the slow verb was used first.

## What was learned

- [tooling] A command that re-creates work under a different trigger must say what else that trigger starts → promote: none

## Tools

- `pytest`, `gh api`

## Open threads

- A workflow with a job that is skipped on every pull request will need the flag on every `rerun`,
  unless it declares a `skip_<job>` input.
