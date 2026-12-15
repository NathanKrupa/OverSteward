---
date: 2026-12-15
repo: oversteward
branch: fix/pytest-test-roots
issues:
  - oversteward#881
session_kind: in-session-pickup
duration: 60min
reviewer: PASS-WITH-FINDINGS findings=1 tokens=unknown
---

# Trajectory — bare pytest and gaudi stay out of local working directories

## Context

An outside audit found that `pyproject.toml` set no pytest `testpaths`, so a bare
`pytest` from the primary checkout recursed into untracked local working
directories and imported anything named like a test. gaudi walked the same
directories, so a clean tracked tree reported errors locally that belong to no
commit. OS#881.

## Trajectory

- The audit proposed `testpaths = ["tests"]`. Checking which tests CI actually
  collects showed 452 come from `shared/scripts/dev/`, and one of those files
  (`test_secret_scan.py`) has no `tests/dev` link. The audit's form would have
  dropped it silently. The fix names both roots, and the sorted collected IDs
  before and after match exactly, apart from the new tests.
- The tests copy the real config into a temp tree with decoys that prove they
  can fire: a pytest decoy writes a sentinel on import, and the gaudi decoy is
  also planted outside the excluded directories, where it must be reported.
- The first red run failed for the wrong reason: two decoys shared a basename,
  so pytest's import-mismatch error, not the missing `testpaths`, caused it.
  Distinct names fixed that.
- Round 1 returned PASS-WITH-FINDINGS. It caught that `reports/` holds tracked
  prose and data, so calling it "untracked" was false, and that the gaudi
  exclude is safe only while no tracked Python lives there. That is now a test,
  and it reddens when a tracked `reports/zz/mutant.py` is planted (git add -N).

## What worked

- [tooling] Comparing sorted collected test IDs from a clean worktree before and after the change proved the collection set was unchanged, without running the suite against untracked files.
- [process] Checking the fix the audit proposed against how CI actually collects tests found a silent coverage loss before it shipped.

## What didn't

- [tooling] Decoy test modules that share a basename make pytest fail collection with exit 2, which reads like the guard firing. A red run's reason has to be read, not just its exit code.

## What was learned

- [design] A path exclusion in a linter config is a claim about what lives at that path; pair it with a test that the claim still holds. → promote: lessons.jsonl
- [functional] `git ls-files -- 'dir/*.py'` matches across subdirectories, because a pathspec `*` matches `/`. → promote: none
