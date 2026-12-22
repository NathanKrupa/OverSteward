---
date: 2026-12-21
repo: oversteward
branch: fix/issue-531-previous-verdict-findings
issues:
  - oversteward#531
  - oversteward#655
  - oversteward#468
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=2 tokens=unknown
---

# Trajectory — a previous verdict must carry the findings it counts

## Context

The review-input assembler took a `--previous-verdict` file holding only the
fence, said "all 6 inputs measured", and gave the re-review nothing to verify
(OS#531). It also refused a real reviewer's `tokens: unknown (<estimate>)`
line (OS#655), and nothing tied the reviewer brief's example block to the
parser that reads it (OS#468).

## Trajectory

The matching rule was chosen from data. Three sources were replayed: the final
answer of every reviewer session still in the local transcripts (565), the
verdict files on disk (37), and every merged PR body carrying a fence across
ten repos (1,623). Each of the 384 raw answers that claims findings writes them
as `N. [class] …`, some bold or indented. A rule asking only for a numbered line
also accepted all 384, but it accepted a PR body whose numbered list was the
checks the author ran. So the class is required and the wrapping is not.

The count is asked by the assembler only. A public PR body may withhold
findings, so the CI gate must keep passing a fence with no list under it.

The refusal exits 2 and writes no document. The other `--previous-verdict`
refusals keep exit 1.

## What worked

- [process] Replaying real reviewer answers before settling the pattern — it showed the loose rule passes a findings-free file, which no invented fixture had suggested.
- [design] Building every malformed-verdict message through one helper — the pointer to the brief cannot be left off a new one by accident.

## What didn't  (cost: trivial)

- [tooling][trivial] The first replay scored 565 of 565, a uniform result — it needed a second pass over the rows and the finding counts before it meant anything → remedy: none

- [process][trivial] A test named for the unavailable-input case could not fail on it, because an unavailable section carries non-blank text; my own mutant inverted the whole condition, which a different test caught, and never dropped that half alone → remedy: assert the property on a bare `Section`

## What was learned

- [functional] A count printed beside a list is a cross-check; compare the two wherever a file carries both — the fence's `findings:` line had been there unused → promote: none

## Tools

- `scripts/review/assemble_review_input.py` [used] — the subject of the change
- `scripts/lint/require_review_verdict.py` [used] — the CI gate that shares its parser

## Open threads

- `check_verdict_capture.py` accepts a captured verdict whose list is shorter than its count; the gap shows only if that capture later becomes a previous verdict.
- The corrected `pr-workflow.md` and reviewer brief reach the two Claude homes only through the shared deploy.
