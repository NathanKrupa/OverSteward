---
date: 2026-12-22
repo: oversteward
branch: fix/issue-883-dispatch-watchers
issues:
  - oversteward#883
  - oversteward#885
  - oversteward#886
  - oversteward#860
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=2 tokens=unknown
---

# Trajectory — The dispatch watchers see a split run, a silent hold and the agent's own span

## Context

Four defects in the tools a session uses to watch its dispatch agents. The
watchdog called a split run finished (OS#883), the prompt watch missed a hold the
harness raised itself (OS#860), the duration check refused correct reports
(OS#885), and the skill named the wrong session id (OS#886). On the night of this
work an agent sat on a permission prompt for 80 minutes with the watch armed.

## Trajectory

I surveyed the shape of about 540 recent subagent transcripts before writing any
of it, and that changed two of the four designs.

**The silent hold.** The stopgap that had worked that night asked whether the
newest call was older than 13 minutes. In the survey, calls made in one turn ran
one after another, so calls had waited up to 35 minutes behind others and then
finished normally. The clock is therefore the last time the transcript moved, and
the call named is the first unanswered one. On that clock every stretch over 13
minutes in the survey was a held prompt or a laptop that had slept.

**The span.** The foreign entries were messages queued for the session, copied
into the subagent's transcript hours before it was launched. Counting only the
agent's own turns fixed those. A few agents were woken by a notification after
they had reported, so the span ends at the last hand-back that carries a report.
With both, 260 of the 262 single reports in the survey agree with their span.

**The split run.** Siblings named `dispatch-<n>-<suffix>` now keep the watchdog
open. A run that moves to another issue's number cannot be recognized, so the
finished line names whatever other dispatch worktrees are live. I chose that over
a `--worktree` option: the option helps only a session that already knows the
agent moved on, and the existing command already takes the next issue's number.

The AG#2736 fixture had been trimmed to its hold, and the trim had dropped the
agent's first turn. One made-up entry stands in for it, so no expected figure
changed.

**Review.** One round. The new test modules import from `tests.dispatch`, which
had no `__init__.py`, so a run scoped to that directory stopped at collection
while the full run stayed green. Two conditions had no test that measured them.
All three are fixed.

## What worked

- [process] Surveying real transcripts before designing — it turned a rule that would have raised false alarms into one that did not, and it supplied the evidence for the threshold
- [tooling] Replaying the finished code over the same transcripts — it measured agreement instead of assuming it

## What didn't  (cost: minutes)

- [tooling][minutes] A new test armed `--watch` against the unfixed code, which polled as an eight-hour watch would, and hung the red run and then a mutant → remedy: give any test of a polling command a zero deadline

## What was learned

- [functional] The age of a tool call is not the time it has been running: calls in one turn queue, so a hold has to be measured from the transcript's last movement → promote: none

## Tools

- `scripts/dispatch/dispatch_run.py prompts` [used] — run read-only over the real store with the new code: 42 transcripts, none held

## Open threads

- A laptop that slept through a call looks the same as a hold. The skill says to run the check once more before stopping the agent.
- A hand-back that reports several PRs carries one duration per PR, and the check compares one of them with the whole run.
