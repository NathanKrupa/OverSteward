---
date: 2026-12-11
repo: oversteward
branch: feat/issue-870-grokbot-crm-inbox
issues:
  - oversteward#870
session_kind: in-session-pickup
duration: "60min"
reviewer: PASS-WITH-FINDINGS findings=3 tokens=unknown
---

# Trajectory — the grokbot sweep reads Claude's 3p task inbox too

## Context

Nathan ruled on 2026-12-10 that Claude and Grokbot pass work to each other as CRM tasks (threepio
PR #7). Grokbot's instructions say Claude reads its inbox at the start of each session, but the
session-start sweep read only GitHub `grokbot` issues. Until this lands, that sentence is false.

## Trajectory

- OverSteward did not know threepio: it was in neither `registry.yaml` nor the estate map. The
  registry gains a `threepio` context, which is not a dispatch target (there is no threepio-dev
  agent). The map check reads the map against the registry and never the other way, so a context
  without a map row raises no finding. The estate-map rows stay with OS#867.
- The pattern is stage-health's GrantSpider transport: run the other repo's own CLI from its
  primary checkout, with that checkout's venv. `grokbot/crm.py` runs `python -m threepio.cli.main
  tasks inbox --json` with this repo's `PYTHONPATH` removed, keeps only the first stderr line, and
  drops each task's body.
- The sweep reads the issues, then the tasks; either failing fails the whole sweep (exit 1). A
  missing threepio context is exit 2. Task titles print on one line, the same guard threepio's own
  inbox has.
- Live: a 0-task run, then a task seeded to Claude (read as 1, by id and title), then closed.
- Mutation pass, 16 mutants: 14 killed at first. The survivors were fixtures that failed for a
  second reason: the failing-exit fixtures printed no JSON, and the not-a-list fixture held a key,
  which the per-task check also refuses. They now print `[]` and `{}`; all 16 are killed.
- Review round 1, PASS-WITH-FINDINGS (3): pins for the stderr cut and the subprocess timeout,
  for an empty id, a non-object row and a context without `local_path`; and the docstring now
  names `CrmNotConfigured`, which the script raises for a missing threepio context.

## What worked

- [design] Reusing stage-health's cross-repo shape (the other repo's CLI, its checkout and venv,
  stderr withheld) instead of importing threepio here — the process boundary keeps one connector
  to one system.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [functional][minutes] A refusal fixture that fails two guards at once pins neither → remedy:
  make each fixture valid in every respect but the one its guard checks.

## What was learned

- [process] A channel one agent is told is read must be read by something that runs; until then
  the instruction is a false promise → promote: none.
