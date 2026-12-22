---
date: 2026-12-22
repo: oversteward
branch: fix/issue-334-flagged-holds-survive
issues:
  - oversteward#334
  - oversteward#345
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=3 tokens=unknown
---

# Trajectory — a held item survives a finalize whatever shape it is in

## Context

The dream cycle's holds wait for Nathan in `data/dream/flagged.jsonl`. A hold in
the older flat schema crashed finalize (OS#345), and one migrated without its key
was dropped in silence, the only copy with it (OS#334).

## Trajectory

The loss came from rewriting the file through a parser: whatever the parser did
not carry was gone. So the open set now works on lines. A line already on disk is
written back byte for byte unless the run raises the same hold again, its key is
computed when it is read, and a line that does not parse is logged, counted and
kept. A migration would have been one more
rewrite of the same kind.

"Does not parse" had to mean "the review surface cannot render it". A string
similarity or a lone surrogate parsed well and crashed the surface writer two
calls later, after the open set had been rewritten.

Draining everything was the second quiet way out. It would have cleared
unreadable lines Nathan had never been shown, so they now stay until named.

The shrink guard compares holds by identity, not by count, because a run that
adds one hold while losing another keeps the count level.

The reviewer found the byte-for-byte claim too broad, the way to clear a keyless
unreadable line undocumented, and three parts of the parsing rules unpinned.

## What worked

- [design] Carrying unknown input verbatim rather than normalising it — each malformed case became the same case, and the byte comparison in the tests is the whole assertion.

## What didn't  (cost: trivial)

- [process][trivial] The malformed-line tests first shared a file with a legacy hold, so on the old code all of them failed for the legacy hold's reason → remedy: give each new test one cause of failure, then read the red messages

## What was learned

- [design] A file that holds the only copy of something is rewritten from its own lines, never from what a parser understood of them → promote: memory

## Tools

- `scripts/dream.py cycle finalize` [used] — against temp stores only

## Open threads

- A dream verb run from a worktree still reads that worktree's empty open set and rebuilds the review surface from it (OS#703). The guard compares the open set with itself, so it does not see that.
