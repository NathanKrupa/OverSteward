---
date: 2026-12-22
repo: oversteward
branch: fix/issue-211-skill-copies
issues:
  - oversteward#211
  - oversteward#578
  - oversteward#81
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=4 tokens=unknown
duration: "45min"
---

# Trajectory — a shared skill and its deployed copy can no longer drift

## Context

`/answer` and `/questions` were the last two skills kept as regular copies, and the
copies were ahead of `shared/`, so both Claude homes received the older text
(OS#578). OS#211 had asked for a report that notices such drift.

## Trajectory

The newer text moved into `shared/` and the deployed files became links. With no
copies left, drift is prevented rather than reported: a test holds every shared
skill to the same set of files on both sides, and the existing link test holds
each file to its target. OS#211 is closed by that test, not by a `/sync-status` row.

Both skills ran `conda run -n Oversteward python`. No conda is installed here, and
`/questions` hid the error, so its loop listed no repositories and read as "no
questions". They now use `.venv/bin/python`.

The review assembler rendered a copy replaced by a link as its full deletion. It
now prints one line, but only when the link's target holds the very bytes and the file
mode that were deleted; otherwise the deletion is shown in full.

`project_status.py` caught every exception and called it an unreadable repo. It now
catches the three kinds a failing `gh` read raises and prints the reason (OS#81).

## What worked

- [design] Comparing git blob ids, so "the same bytes" is measured and not assumed from the link's name.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [tooling][minutes] The first version compared the bytes alone, so a script that lost its executable bit read as unchanged, which the review found → remedy: before a summary line replaces a diff, list everything the diff showed.
- [tooling][minutes] The guard on the new mode survived its mutant until a link replaced by a binary file was tried: without the guard its bytes were passed to git as a path → remedy: look for the input the guard exists for before calling it redundant.

## What was learned

- [process] A command whose stderr is discarded turns a missing interpreter into an empty answer → promote: none

## Tools

- scripts/review/assemble_review_input.py [used] — changed here, and assembles this change's own review

## Open threads

- OS#578 item 5, whether the link test should require presence, is a decision.
