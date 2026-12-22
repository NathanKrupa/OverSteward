---
date: 2026-12-22
repo: oversteward
branch: fix/issue-856-filed-lapse
issues:
  - oversteward#856
  - oversteward#913
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=3 tokens=unknown
---

# Trajectory — A filed Sentry verdict lapses with its issue, and a north-star line counts in the docs' words

## Context

Two session-start sweeps gave a wrong answer without saying so. The Sentry sweep
treated `filed` as final, so once the repo issue closed the Sentry issue stayed
unresolved with no way to rule on it again (OS#856). The north-star review
counted a merged PR as naming a scorecard row only when its line equaled the row
id exactly, so it reported nearly every PR as naming none (OS#913).

## Trajectory

**The lapse** mirrors the stage-health sweep: the same prefix table, the same
issue-state reader and the same three answers (open holds, closed or missing
lapses, anything else is an error). Two things differ. Recorded refs carry a note
after the issue, so the sweep reads the issue the ref opens with. And `record`
still accepts a `filed` ref that names no issue, because refusing it would change
an existing command; it says the next sweep will offer the issue again. Refs may
also be written `owner/name#12`, so an issue in a repo with no prefix is not
offered forever.

**The match** is option 1 of the issue. The whole line is tried as well as the
part before the explanation, since a row's own name may hold a comma or a dash. A
full stop ends the row only at the end of a word, and a hyphen only beside a
space or doubled, because row names hold both.

I ran both against real data, read-only and with no verdict recorded. Six Sentry
issues came back, each because its filed issue had closed. Over seven days of
merged PRs in the repo with a scorecard, the old rule counted 1 of 79 as naming a
row and the new one counts 36, with 5 lines in the unmatched group.

**Review.** One round. GitHub answers 410 rather than 404 for a deleted issue, so
one deleted issue would have stopped every sweep with no way to clear it. The
shared reader now calls a deleted issue missing, for the stage-health sweep too.
Three parts of the matcher's pattern had no test, and two sentences were out of
date. All fixed.

## What worked

- [functional] Copying the sibling sweep's rule, reader and wording — nothing about the lapse had to be designed
- [process] Running the matcher over a week of real PR bodies — it showed the size of the miscount, and that none of the five unmatched lines was a row in other formatting

## What didn't  (cost: minutes)

- [tooling][minutes] The mutation script counted a line of the tool's own error output as a test error, and called two kills invalid → remedy: match pytest's `ERROR tests/` prefix

## What was learned

- [functional] A verdict that hands work to another tracker should be read as "while that tracker is open", never as final → promote: none

## Tools

- `scripts/dev/with_test_env.py` [used] — ran the read-only check with the Sentry token without printing it

## Open threads

- A Sentry issue ruled `fixed` or `noise-resolved` that happens again reopens in Sentry, but the ledger still leaves it out of the sweep.
