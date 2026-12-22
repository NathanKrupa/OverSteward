---
date: 2026-12-22
repo: oversteward
branch: fix/issue-388-card-rules
issues:
  - oversteward#388
  - oversteward#391
  - oversteward#410
  - oversteward#504
  - oversteward#460
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=5 tokens=150000 (harness: 12613 output, 143699 cache-write)
---

# Trajectory — Card rules checked against the repos they describe, and a reviewer's traces named

## Context

Four issues ask for lines in the agent cards and the playbook (OS#388, #391, #410,
#504). A fifth asks that a reviewer which leaves something in the author's worktree
be caught by a check instead of a sentence (OS#460). All were filed between August
and September.

## Trajectory

**Facts first.** Each fact was checked on the branch agents use before it went into a
card. Two of the issues' own facts had expired. fiscus now declares gaudi as a dev
dependency, so its `.venv/bin/gaudi` exists and the card's commands were already
right (OS#410). grantspider's `make verify` has run the `integration` marker since
2026-11-22, so "both deselect it" is now true only of its `ci` job (OS#504). The rule
the issue wants still holds, for a narrower reason, and the card states that reason.
The pyright fault did reproduce, on an exported copy of fiscus: 51 phantom missing
imports, and none with `--pythonpath`.

**`[cost]` (OS#391): enforced.** Of the *What didn't* bullets written since August,
about 97% already carry one. Softening the template would have let the few drift
further; enforcing asks nothing of an author who follows it.

**The reviewer's traces (OS#460).** The issue asked the reviewer to snapshot the
worktree itself. The process that broke the rule would then be the one reporting it.
The launcher brackets the reviewer, so it takes both listings, and the capture check
prints the difference. It reports and never fails: the author's own tools can write
there during a review, and nothing can tell whose write a path was.

**What the review found.** The report could say a worktree was clean when it was not:
a reviewer that committed to the author's branch left no path for git to list, and the
author would have pushed that commit. The commit and branch are now compared, and the
clean sentence says what it does not compare. Three live conditions had no test of
their own; each now has one, seen red under its mutant.

## What worked

- [process] Reading each fact in the repo it describes before writing it down — two of the nine had expired, and the card would have taught both

## What didn't  (cost: trivial)

- [tooling][trivial] Naming grantspider's full gate by its command in the gotchas broke a test that keeps the command after the review step → remedy: say "the full gate" outside the step that runs it
- [tooling][trivial] A `.venv/` ignore line does not cover the link a worktree gets, and the playbook said every repo ignored it → remedy: the playbook now says which pattern misses it
- [tooling][trivial] One fixture changed a file's size and time together, so four compared fields covered for each other → remedy: one fixture per field, each holding the other fields still

## What was learned

- [design] A rule about what a process must not leave behind is measured by whatever starts and ends that process, not by the process → promote: doctrine
- [process] An issue's own facts age like a card's: check them again at pickup, and correct the issue's reason even when its rule survives → promote: memory

## Tools

- `src/oversteward/review_trace.py` [NEW] — lists a worktree, ignored paths included, and names what changed

## Open threads

- A file added inside an untracked or ignored directory that was already there is not seen: git lists such a directory as one entry.
- The four cards take effect in the other repos' sessions at the next shared deploy.
