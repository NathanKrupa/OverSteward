---
date: 2026-12-22
repo: oversteward
branch: fix/issue-454-reviewed-gaudi
issues:
  - oversteward#454
  - oversteward#652
session_kind: in-session-pickup
duration: "1h"
reviewer: PASS-WITH-FINDINGS findings=3 tokens=unknown
---

# Trajectory: the gaudi that reads a review's files is the reviewed checkout's own

## Context

OS#454 and OS#652 are one defect. The review input's gaudi section could come from a gaudi other than
the reviewed checkout's, at another version, while the header said every input was measured. OS#552 had
since put the checkout's `.venv` first. Two cases were left: a gaudi worktree, whose `.venv` binary
imports the primary checkout's source, and a checkout that names gaudi but has none installed, which
fell back to the assembler's.

## Trajectory

The choice moved out of the collector into `reviewed_gaudi.py`: gaudi's own tree, then the checkout's
`.venv`, then no answer when the repo names gaudi, then the assembler's with a sentence saying so. Every
section opens with the version and path that answered.

All tests were green with stand-in gaudis. A run over the nine real checkouts then refused gaudi's own
tree: run as a module it prints `python -m gaudi.cli, version …`, and the version is the installed
package's, 0.3.0, while the tree is 0.4.1. A tree is now named by its `pyproject.toml`.

The review found the same trap one step on: gaudi's rule packs also come from the installed package, so a
pack the tree adds never loads and the report does not say so. Such a tree is now unmeasured.

## What worked

- [tooling] A read-only run over every real checkout before review found the one case the stand-ins had wrong.
- [design] Passing the interpreter in as a parameter let each test build its own assembler with no patched global.

## What didn't

- [functional] [minutes] The stand-in tree printed the version line I expected, not the one gaudi prints, so twenty green tests covered a tree that could never be read.

## What was learned

- [tooling] `importlib.metadata` answers for the installed package, so a source tree put first on the path still reports the installed version and loads the installed plugins → promote: memory
- [process] A stand-in for a real tool is copied from that tool's output, never from what it ought to say → promote: doctrine

## Tools

- `pytest`, a mutation script (18 mutants), a read-only probe of nine checkouts

## Open threads

- A worktree of a repo that names gaudi now needs its `.venv` link before assembly, or the section is unmeasured.
