---
date: 2026-12-22
repo: oversteward
branch: fix/issue-866-dream-unit-path
issues:
  - oversteward#866
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=1 tokens=unknown
duration: "15min"
---

# Trajectory — the dream timer's run can find the claude and jq it starts

## Context

A dream run started by the timer opens a roadmap PR only after an adversarial
review, and that review is a nested `claude`. The unit set no PATH, so the nested
launch and `jq` were both "command not found", and three runs in a row left a
worktree with no PR (OS#866).

## Trajectory

The unit now sets PATH, with `~/.local/bin` first. The issue's second point, a
missing launcher that looks like an empty review, was already fixed when the
launch moved into `review_run.py`: it records exit 127 and prints NOT LAUNCHED,
and two tests cover it. So the change is one line in the unit, the README, and a
test that expands the unit's own Environment lines and starts both tools by name.

## What worked

- [tooling] Running a shell under exactly the environment the unit declares, instead of matching its text — the test goes red on the old unit for the reason the run failed.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [process][trivial] Two of the issue's four fixes were already in place under other issues → remedy: read the current code before planning from an issue's list.

## What was learned

- [tooling] An absolute ExecStart hides a missing PATH: the outer command starts and only what it launches fails → promote: none

## Tools

- systemd unit files [used] — read only; nothing was installed, reloaded or started

## Open threads

- The installed unit is a copy: it takes effect once the file is copied to `~/.config/systemd/user/` and the user manager reloaded.
- `sentry-triage.service` also sets no PATH; nothing it runs is known to need one.
- The two roadmap worktrees the failed runs left are still standing, to be finished or retired.
