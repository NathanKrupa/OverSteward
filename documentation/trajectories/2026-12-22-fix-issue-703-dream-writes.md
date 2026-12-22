---
date: 2026-12-22
repo: oversteward
branch: fix/issue-703-dream-writes
issues:
  - oversteward#703
  - oversteward#700
  - oversteward#643
session_kind: in-session-pickup
reviewer: PASS findings=0 tokens=unknown (round 2; round 1 BLOCK findings=4; harness: 261856 cache-write, 1262901 cache-read, 20815 output)
---

# Trajectory — A dream write drops nothing it does not understand

## Context

Two ways a write to the memory store lost something quietly, and one backup test
that failed now and then.

## Trajectory

**Holds (OS#703).** Three commands rebuild the review surface from an open set whose
default path comes from where the code sits. In a session worktree that set is empty,
so the surface came out empty. The issue left two options open. Refusing was chosen
over quietly reading the primary checkout's files: a worktree run is usually trying
out a change, and pointing it at live state is the more surprising of the two. The
refusal comes before the run lock, and naming the paths still works.

**Keys (OS#700).** The renderer wrote three keys and dropped the rest. The unknown
ones are now carried as the text they were written in, so quoting and comments
survive; where that text does not read back alone, the values are kept and re-dumped.
Folding them into `metadata` was the other option, and it would have changed the
format another reader expects.

**The clock (OS#643).** The sweep read a clock that had come out behind the snapshot it
followed. The row was right to be red, so the row stays strict and the test's clock
moved. A new test pins the strictness against a real snapshot.

**Round 1 blocked, rightly.** The guard asked whether a path was given, and the fallback asked whether it was empty. An empty value was both, so `drain --flagged ""` would have emptied the live open set, where the old code crashed first. An empty path is now refused while the arguments are read, and both questions are `is None`. The same round found that kept text was checked alone and not in the note it goes into; the whole block is now read back before it is used.

## What worked

- [functional] Running the real CLI from a copied tree whose `.git` is a file or a directory — the default paths come from the module's own location, so nothing had to be patched
- [functional] Counting over the real store before and after, read-only — the number of re-rendered notes did not move at all, and the keys lost went to none, which is the measure that mattered

## What didn't  (cost: minutes)

- [functional][minutes] Changing an option's default from a path to None let an empty value reach a fallback it never could before → remedy: when a default becomes None, test the empty string at every reader of that option
- [process][trivial] The first red run stopped at the exit code and never showed the harm → remedy: assert the thing that was damaged first, then the exit code

## What was learned

- [functional] A default path taken from the code's own location means "this checkout", and in a worktree that is a different, empty place; a command that writes shared state must say which it wants → promote: none
- [functional] Text cut from one YAML document is valid in another only where it lands, so check the document, not the piece → promote: none

## Tools

- none beyond the usual gates

## Open threads

- What moved the clock in OS#643 was not caught in the act. A 100-second sample on 2026-12-22 saw it set forward ten times, by up to 0.73 s, and never back
