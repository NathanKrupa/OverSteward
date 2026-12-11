---
date: 2026-12-11
repo: oversteward
branch: docs/issue-867-estate-map-crm
issues:
  - oversteward#867
session_kind: in-session-pickup
duration: "40min"
reviewer: PASS-WITH-FINDINGS findings=2 tokens=95000
---

# Trajectory — the estate map learns the outreach CRM and the Grokbot task channel

## Context

OS#867 recorded Nathan's 2026-12-07 decisions: outreach moves to Grokbot, and a CRM joins the estate.
It was written before the CRM got its own repo (threepio) and before the 2026-12-10 ruling that
Claude and Grokbot talk through CRM tasks. A comment on the issue proposed the rescope; this PR
carries both.

## Trajectory

- Rows, per the issue and its rescope comment:
  - **Repos:** `threepio` gains a repo row, and marketing-manager's purpose now matches the
    pending cutover.
  - **Capabilities:** `mm.resource-outreach` is parked, with its marketing-manager path.
    `mm.grokbot-outreach` now shows both channels. There is a new `mm.crm`, claiming threepio's
    `src/`. The sweeps row names CRM tasks.
  - **Seams:** S-15 is narrowed to code defects, and there is a new two-way S-16.
  - **Invariant:** a new I-24, cited by its first code guards (the one-line rendering in `3p tasks
    inbox` and in the grokbot sweep).
  - **Liabilities:** L-MKT-1 is rewritten, and there is a new L-CRM-1, which adds that Grokbot's
    role can edit every task.
- Facts measured, not copied from the issue:
  - Both outreach timers are `disabled` (`systemctl --user is-enabled`).
  - `src/marketing_manager/` and threepio's CI exist on origin.
  - The CRM's record counts come from the 2026-12-09 import census.
  - The Grokbot role's limits come from its 2026-12-10 permission check.
- `mm.crm` is `building`, not `planned`: it is deployed and holds data, but mailbox sync, the
  send-cap check, the backup drill and liveness coverage are not built.
- The check reports 10 findings on the branch and the same 10 on master, all in GS and AG rows; none
  names a row this PR touches. Emptying I-24's `capabilities` gave the link-mismatch finding, and
  restoring it cleared that.
- The old `mm.resource-outreach` shape named the sender's address; the rewrite drops it.
- Review round 1, PASS-WITH-FINDINGS (2). I-24 claimed every field Grokbot writes prints on one
  line; a task body prints indented over several lines, and the sweep's `grokbot` issue titles are
  not one-lined. The row now says what the code keeps. S-16 now qualifies the recipient rule as
  enforced for Claude only. The first over-claim was copied from threepio's own trajectory note
  rather than checked against the code.

## What worked

- [process] Diffing the check's findings against master's before reading them — the 10 findings
  were all inherited, which a bare count could not show.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [process][minutes] The issue was scoped before the CRM got its own repo and the task channel
  existed, so its rows named the wrong repo and CLI → remedy: rescope by comment first, then build
  from the issue plus the comment.
- [process][minutes] An invariant row was written from a trajectory note's summary of a guard, not
  from the guard, and over-claimed it → remedy: cite an invariant's guard only after reading its code
  path for every field the claim names.

## What was learned

- [design] The map checks the map against the registry in one direction only, so a registry context
  may exist without a map row; registering a repo and mapping it can be separate PRs → promote: none.
