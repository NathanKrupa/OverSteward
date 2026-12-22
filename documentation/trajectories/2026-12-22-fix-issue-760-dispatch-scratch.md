---
date: 2026-12-22
repo: oversteward
branch: fix/issue-760-dispatch-scratch
issues:
  - oversteward#864
  - oversteward#868
  - oversteward#837
  - oversteward#760
  - oversteward#737
  - oversteward#499
  - oversteward#747
  - oversteward#605
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=4 tokens=unknown
---

# Trajectory — Every dispatch card launches and waits through one script, in its own scratch directory

## Context

The mechanism for a review wait keyed to its own worktree merged in PR #927. The
cards, the playbook and the dispatch skill still told agents to build their own
waits, and still left each agent to choose where its scratch files go, in a
directory every sibling shares.

## Trajectory

Each card's hand-written launch became one `review_run.py launch` line and one
`review_run.py wait` line. The wait rule names a deadline for every wait and
forbids the shapes that leaked: a match on a process name, and a file's
existence alone. A test searches every agent card, skill and reference, and the
advice printed by the endless-substitution guard, which was still prescribing
one of the forbidden shapes.

The dispatch brief now carries each agent's scratch directory, so the agent is
handed a path instead of choosing one. The cards say a mutation script must
refuse a target outside its own worktree.

The skill said "No `run_in_background`", which reads as leaving the flag out, and
leaving it out is what launches in the background. It now gives the value.

## What worked

- [process] Searching for the forbidden shape everywhere an agent takes advice, not only in the cards — the guard's own refusal message was prescribing it

## What didn't  (cost: small)

- [tooling][small] A regex with a careless alternative swallowed half a section out of eight cards → remedy: the pinned-text tests went red at once, and the cards were rebuilt from the commit
- [process][small] The review found that a later round's launch moved to its own number and its wait did not, so the wait would have ended on round 1's launch → remedy: the cards name every place the round goes, and a test pins it

## What was learned

- [design] An instruction to leave a flag out depends on a default the reader cannot see; name the value → promote: none

## Tools

- `scripts/review/review_run.py` [used] — launched and waited on this change's own review

## Open threads

- OS#747's second acceptance item needs a guard at the Bash tool. It stays open.
- OS#605 stays open until the shared deploy carries the skill to both Claude homes.
