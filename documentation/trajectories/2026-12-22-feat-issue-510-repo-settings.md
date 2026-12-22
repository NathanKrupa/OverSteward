---
date: 2026-12-22
repo: oversteward
branch: feat/issue-510-repo-settings
issues:
  - oversteward#510
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=2 tokens=unknown
duration: "25min"
---

# Trajectory — /sync-status reads each dispatch target's delete_branch_on_merge

## Context

The merge and cleanup doctrine rests on GitHub deleting a merged head branch and
retargeting its open children. That setting had been checked by hand, once, and
nothing would notice it being switched off (OS#510).

## Trajectory

`repo_settings.py` is a new inner connector over `gh api repos/<owner>/<repo>`,
reusing the intake package's `gh_json`. `diff_state` turns its rows into findings.
Off is drift. A reply without both settings is a could-not-read, because GitHub
leaves them out for a caller who may not see them, and an absent key read as false
or true would each be a wrong answer. `allow_auto_merge` is listed and never judged.

The change was drafted together with a check for skill copies that drift (OS#211).
That half was dropped: OS#578 links the last two copies, after which a test can
forbid the drift instead of a report noticing it.

## What worked

- [design] Requiring both settings to be booleans, so a caller without the right permission reads as unreadable rather than as compliant.
- [process] A live run over the real registry before review: 8 of 8 targets read, the setting on in all of them.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [process][minutes] The first draft carried the skill-copy check and four doctrine files, which put it at 17 files → remedy: split by question before drafting, not after counting.

## What was learned

- [design] When a pair can become a link, a drift report on that pair is work with an end date → promote: none

## Tools

- scripts/diff.py [used] — live read-only run

## Open threads

- The doctrine that says the setting was "verified by hand" is corrected in the OS#573 change, which already edits those files.
