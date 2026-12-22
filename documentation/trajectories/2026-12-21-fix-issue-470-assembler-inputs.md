---
date: 2026-12-21
repo: oversteward
branch: fix/issue-470-assembler-inputs
issues:
  - oversteward#470
  - oversteward#549
  - oversteward#483
  - oversteward#529
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=4 tokens=unknown
---

# Trajectory — the review assembler gathers what the change is, and only that

## Context

Four defects in how `assemble_review_input.py` gathers its inputs. `--since`
handed the reviewer every commit a back-merge brought (OS#470), `--issue` took
one issue where a PR closed two (OS#549), a detached checkout wrote
`branch=HEAD` into the round ledger (OS#483), and a failed run left the last
document in place looking current (OS#529, the assembler's part only).

## Trajectory

OS#470 proposed diffing from the merge base of the reviewed commit and HEAD.
That merge base is the reviewed commit itself, so the formula changes nothing.
Its other suggestion, a first-parent walk, loses a conflict resolved inside the
merge commit. The delta now runs from the tree `git merge-tree` makes by merging
the base commit HEAD carries into the reviewed commit. A clean back-merge is on
both sides and drops out; the author's commits and every departure from git's
own merge are on one side and stay.

Replayed on the six back-merges in this repo's own history: one that brought
225 files gives an empty delta, and two whose conflicts were settled by taking
one side whole show the dropped side, which `git show --cc` prints as nothing.

A conflict can also be settled without changing a byte, by keeping a file the
base deleted. No diff shows that, so git's own conflict list is printed above
the diff.

The review found two wrong turns. A failed run deleted the earlier document,
which could be a blind round's only copy, counted and not yet reviewed; it is now
marked `# STALE` in place. And a detached commit was given to the one branch that
carried it, which can be a stacked child; only a branch whose tip it is counts now.

## What worked

- [design] Letting git build the merged tree and diffing from it — one rule covers clean, conflicted, repeated and partly dropped merges, with no walk over commits.
- [process] Running the issue's own proposed formula as a mutant — it fails six fixtures, which settles the design question in the test file.

## What didn't  (cost: trivial)

- [tooling][trivial] The mutant that skips `merge-tree`'s exit code survived, because the diff after it fails on an empty tree name → remedy: a stub git that prints a tree and then fails now pins it

- [design][minutes] The fallback from "tip" to "carries" guessed a name in a function whose docstring forbade guessing → remedy: when a rule says refuse, look for the branch that does not

## What was learned

- [functional] An issue's proposed fix is a hypothesis; evaluate it on the shape it is meant to fix before building it → promote: none
- [tooling] `git show --cc` is blind to a conflict settled by taking one side whole; diff against `git merge-tree --write-tree` to see it → promote: memory

## Tools

- `git merge-tree --write-tree` [used] — git's own merge without a checkout or a ref
- `scripts/review/assemble_review_input.py` [used] — the subject of the change

## Open threads

- The other `env python` shebangs under `scripts/` are still OS#529's.
- The dev cards and the reviewer brief reach the two Claude homes only through the shared deploy.
