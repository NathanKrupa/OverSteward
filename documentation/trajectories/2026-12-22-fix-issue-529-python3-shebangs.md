---
date: 2026-12-22
repo: oversteward
branch: fix/issue-529-python3-shebangs
issues:
  - oversteward#529
session_kind: in-session-pickup
duration: "30min"
reviewer: PASS findings=0 tokens=unknown
---

# Trajectory: 28 scripts ask for python3, and a test holds the rest to it

## Context

OS#529 reported that the review assembler's shebang named a bare `python`, which this machine lacks, so
the documented command exited 127 and assembled nothing. OS#470 had fixed that one script, its cards and
its stale output. Thirty other scripts still carried the same line.

## Trajectory

A grep of the whole repo found thirty files. Two are commit hooks (`gaudi_check_files.py`,
`trajectory_tags.py`), which pre-commit starts as `python <path>`, so their shebang is never read; they
were left alone because hook files were out of bounds for this run. The other 28 changed by one line.
The issue asked for one grep; a test now makes that grep on every run and names the two exceptions.

## What worked

- [tooling] Comparing the found set with the named exceptions, by equality, so fixing a hook later turns the test red until its exception goes too.

## What didn't

- [process] [trivial] OS#470 fixed the reported script and left its family, though this issue's scope already named the family.

## What was learned

- [process] A fix for one bad line in a family of files needs a test over the family, or the rest wait for the next person to hit one → promote: none

## Tools

- `git grep`, `pytest`

## Open threads

- The two commit hooks keep the bare shebang until a change that may touch hooks.
