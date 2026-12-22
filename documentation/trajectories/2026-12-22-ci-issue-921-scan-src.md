---
date: 2026-12-22
repo: oversteward
branch: ci/issue-921-scan-src
issues:
  - oversteward#921
session_kind: in-session-pickup
duration: "30min"
reviewer: PASS-WITH-FINDINGS findings=2 tokens=unknown
---

# Trajectory: CI scans src/ on its own, so an import cycle there turns it red

## Context

OS#921: CI's gaudi step scans the repo root, and gaudi names a module by its path from the directory it
scans. From the root no `oversteward.*` import resolves, so four import cycles reached master under a
green CI (OS#888, mended in OS#920).

## Trajectory

A second step scans `src/`. The issue asked for proof that it can fail, so the test runs CI's own command
lines, read out of `ci.yml`, over a small checkout holding a cycle: the root scan passes it, the `src/`
scan reports DEP-001. The issue also asked whether the commit hook has the gap. It does: run on both
halves of the same cycle, `gaudi_check_files.py` exits 0. The hook was out of bounds here and stays as
it is.

The review found the first comment claimed too much. gaudi looks a relative import up by its last name
alone, so a cycle through `from .models import …` can still pass when two packages have a `models`. The
comment now says so.

## What worked

- [tooling] Reading the commands out of the workflow file, then running them, tests the gate CI runs and not a copy of it.

## What didn't

- [tooling] [hours] A scan that covers a directory was taken to cover every rule over it, and the workflow's comment said so for months.

## What was learned

- [tooling] A cross-file lint rule depends on the directory it is started from; prove each gate red on a cross-file fixture, not only on a one-file finding → promote: memory

## Tools

- gaudi 0.3.0 and 0.4.1 (same result on both), `pytest`

## Open threads

- The commit hook reads one file at a time and cannot see a cycle. CI now sees one made of
  absolute imports.
- gaudi resolves relative imports by bare name and never resolves `from . import x`; that is gaudi's to fix.
