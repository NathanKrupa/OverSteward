---
date: 2026-12-22
repo: oversteward
branch: feat/issue-64-gather-from-origin
issues:
  - oversteward#64
session_kind: in-session-pickup
duration: "40min"
reviewer: "round 1 PASS-WITH-FINDINGS, 3 findings, tokens unknown (harness: 8857 out, 118371 cache write, 645346 cache read)"
---

# Trajectory — /sync-status reads every repo-side surface from the origin ref

## Context

`/sync-status` read CLAUDE.md, `.claude/settings.json` and `.gitleaksignore` from
each repo's local checkout, which lags origin (OS#64). The dev-family and hook
audits had since moved to `origin/<branch>`; these three surfaces were left behind.

## Trajectory

The issue asked for git reads behind an injected seam. That seam already existed:
`GitRepo` in `dev_family.py`, and `hook_registration.py` already took the family
audit's rows so that one fetch served both. `gather_state` now takes the same rows
and follows the same rule: an absent ref, or a ref whose fetch failed, is a
could-not-read (exit 2) and never a repo with no CLAUDE.md.

Reading blobs instead of text files dropped Python's newline translation, so a
CLAUDE.md committed with CRLF would have lost its managed block. It is normalised
and has its own test.

## What worked

- [design] Took the existing audit's rows and connector instead of adding a second git reader — one fetch per repo, and, after review found a second copy of the rule, one definition of an unread ref (`RepoFamilyStatus.why_unread`).
- [tooling] Mutating each branch of the read (working tree, HEAD, hard-coded branch, each guard) — every one was killed by the test written for it.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [functional][trivial] The first draft reported "no CLAUDE.md" for an absent ref — a missing file and an unread ref give the same `None` from git → remedy: decide readability from the family row before any blob is read.

- [process][minutes] No test covered a fetch that succeeds, the path every default run takes, because the fixture repos have no remote; the reviewer's mutant survived → remedy: a fixture cloned from a real local origin, and both scripts run end to end.

## What was learned

- [functional] Moving a text read to a git blob loses newline translation, so any regex with a bare newline needs a CRLF fixture → promote: none

## Tools

- scripts/diff.py [used] — live read-only run over the ten repos with a checkout

## Open threads

- OS#510 (repository settings) and OS#211 (skill copies) are the rest of the `/sync-status` work.
