---
date: 2026-12-22
repo: oversteward
branch: fix/issue-933-false-all-clear
issues:
  - oversteward#933
  - oversteward#705
  - oversteward#452
  - oversteward#743
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=2 tokens=unknown (harness: 113001 cache-write, 543126 cache-read, 9929 output)
---

# Trajectory — Four checks that read as clean when they had lost the finding

## Context

Four small checks shared one fault: each could drop what it was meant to report
and still print a clean result, or, in one case, refuse a whole file over one
character.

## Trajectory

**Sentry verdicts (OS#933).** A `fixed` or `noise-resolved` verdict now counts
only while the error has not been seen since it was recorded. The issue asked for
a decision on an event at the exact moment of the verdict: it comes back, because
nothing shows the verdict covered it. A time that cannot be read, or that names no
zone, comes back too. The ledger format did not change, and the snapshot gained
one key that older snapshots may lack. A read-only run against the real ledger
brought back three `noise-resolved` errors that had happened again, which no sweep
had shown.

**The store root (OS#705).** The issue's example was a directory of mode 000. In
`measure` that already raised, by accident, when it sized the index file; the
silent zero was in `resolvable_names`, and in `measure` for a directory that may be
searched but not listed (mode 111). The probe sits in the one function both call,
and both modes are fixtures.

**Trajectory notes (OS#452).** Exit 2, not 1: no bullet was judged, so "violations
found" would be as wrong as "clean". Of the 340 existing notes one changes, a note
whose single section holds prose and no bullet; it is legacy, and the hook reads
only the notes a commit touches. Two partial forms are refused as well, since they
pass today for the same reason: one section fenced off beside a tagged one, and a
fence never closed. No existing note has either.

**The shelve ledger (OS#743)** splits on `\n` alone.

**Review.** One round. No test held an open `filed` verdict against an error seen
since, so applying the new rule to `filed` as well would have passed the suite; the
fixture is added. The backstop's README still described the sweep the old way. Its
systemd unit carries the same old wording in `Description=` and is left alone here,
since this pickup was told to change no unit.

## What worked

- [process] Running the new note rule over every existing note before choosing the exit code — it showed one note changes, so there was no legacy question to settle
- [functional] Running the changed sweep against the real ledger without writing anything — three errors came back at once, so the gap was live and not only read in the code

## What didn't  (cost: trivial)

- [tooling][trivial] A pytest base directory outside `/tmp` turned four shelve CLI tests red, since they confine the ledger to the temp directory → remedy: run that file with the default base directory
- [process][trivial] The mutant I wrote for "filed uses the clock too" also broke the time it compared, so it died for the wrong reason and hid a missing fixture → remedy: write a mutant as the plausible wrong edit, not as a variant sure to fail

## What was learned

- [functional] A permission fixture needs more than mode 000: a directory that may be searched but not listed takes a different path through `pathlib` and is the one that reads as empty → promote: none

## Tools

- none beyond the usual gates

## Open threads

- `sentry-triage.service` still says "no recorded verdict" in its `Description=`.
- `list_unresolved_issues` asks Sentry for one page of 100 and does not say when there are more.
