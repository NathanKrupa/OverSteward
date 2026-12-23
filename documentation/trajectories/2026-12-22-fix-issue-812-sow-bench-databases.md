---
date: 2026-12-22
repo: oversteward
branch: fix/issue-812-sow-bench-databases
issues:
  - oversteward#812
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=6 tokens=unknown
duration: "55min"
---

# Trajectory — sow drops the test databases its verify made

## Context

`sow.py --apply --verify` runs the target's gate in a throwaway worktree. In a repo
with a bench the gate creates databases named after that worktree, and sow removed
the worktree without dropping them, so each verified run left some behind (OS#812).

## Trajectory

The issue left three questions open. The answers built here:

- Which doctor: OverSteward's own, loaded from the canonical family, not the
  target's. Another repo's script is not run, and an older copy there does not matter.
- Which name: the worktree moved from a temporary directory into the target's
  `.claude/worktrees/`, with a random ending. Old and new `worktree_db.py` agree on
  what a tree there is called, so a target that has not been synced yet still works.
- What an unconfirmed drop does: it is added to the context's outcome with the
  `sweep` command, and changes no outcome. A sync that was pushed has shipped, and
  the worktree goes either way, because leaving it would hold the sync branch.

## What worked

- [design] Running the real doctor in the tests against a scripted docker, so the names dropped are the names the family derives.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [tooling][minutes] The doctor loaded by path failed on its first dataclass, because a dataclass looks its module up in `sys.modules`. The connector reported that as "did not confirm", and three tests caught it → remedy: register a module before executing it.
- [process][minutes] The review was launched before the full suite's result was read, and the suite had two reds in a test file the change does not touch → remedy: read the gate before spending a round.
- [design][minutes] One message covered both "a drop failed" and "docker was not asked", so a target with no bench would have read as a leftover on every sync → remedy: three wordings, and the ending those databases have, since `sweep` calls only some of them orphans.

## What was learned

- [design] A connector that turns every failure into a report needs a test of the success path, or a broken loader reads as a docker that was down → promote: none

## Tools

- scripts/dev/worktree_doctor.py [used] — loaded by the new connector

## Open threads

- No real sow was run. The first verified run is the live check: its outcome should name no database, and `worktree_doctor.py sweep` over the target should find none.
- Five target repos have no bench and no `.worktree-bench` file saying so, so their outcomes read "test databases not looked for" until each declares it.
- One target repo does not ignore `.claude/worktrees/`, so its checkout shows that directory as untracked while a run is in progress.
