---
date: 2026-12-22
repo: oversteward
branch: fix/issue-448-test-guards
issues:
  - oversteward#448
  - oversteward#463
  - oversteward#453
  - oversteward#274
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=2 tokens=unknown (harness: 134456 cache-write, 585804 cache-read, 12125 output)
---

# Trajectory — Four guards that could lose what they guard without going red

## Context

Three guards in our own tests had each been shown to pass while missing something:
a scan whose directories could vanish (OS#448), a forbidden sentence that a re-wrap
hid (OS#463), and a placeholder rule that swallowed a claim (OS#453). The tool
registry had no guard at all, and its generator listed untracked files (OS#274).

## Trajectory

**What is scanned (OS#448).** A check on each directory catches a rename but not a
surface nobody listed. So every tracked document is either scanned or set aside with
a reason, and a new one has to be placed. The scan reads git's file list, which also
keeps it out of the worktrees nested under `.claude/`.

**Wrapped claims (OS#463).** The issue suggested joining paragraphs first. The pattern
now matches a single line break wherever it matched a space, which needs no joiner and
keeps line numbers. Quote and comment markers are removed first, since they stand
between the two halves. A blank line still ends a sentence.

**Placeholders (OS#453)** are removed from each physical line before any joining. No
card has a slot that wraps.

**The registry (OS#274).** Ignoring the timestamp in the comparison would have
stopped the flapping and left the conflicts. In throwaway repos, every pair of four
branches that each added a tool conflicted, on the timestamp alone. The total was
worse: two branches write the same new number, merge cleanly, and leave it wrong, which
would have turned master red after a green PR. Both lines are gone, so the comparison
is exact, and none of the same six pairs conflicts.

**Review.** One round. The new coverage tests read git's list, while the guards run on
another function's list, so emptying that function passed: the very fault OS#448
reports, moved one step along. They read the same list now. The generator's docstring
also promised every repo an exact comparison, which one with console scripts cannot
have, since those rows depend on what is installed.

## What worked

- [process] Measuring conflicts between branches before choosing the format — it showed that excluding the timestamp, as the issue asked, was not enough

## What didn't  (cost: minutes)

- [tooling][minutes] I put the mutation script under `timeout`, which killed it before it restored a file, and a mutant stayed in the canonical generator → remedy: never put a kill timer on a mutation run; check the tree against the mutant list after any interrupted one
- [functional][minutes] I tested the constants that say what is scanned and not the function the guards are run on → remedy: pin coverage on the exact list a parametrized test receives

## What was learned

- [design] A generated file that is committed must hold no line every run rewrites and no total, or two clean PRs conflict, or merge into a file that is wrong → promote: doctrine

## Tools

- none beyond the usual gates

## Open threads

- `data/workflow_registry.md` carries the same timestamp and total, and has no guard.
- Text after an opening code fence is still not scanned for volatile facts, which OS#453 suggested considering.
- Other repos keep their own copy of the generator until the next sow; their registries lose the two header lines then.
