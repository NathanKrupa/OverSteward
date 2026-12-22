---
date: 2026-12-22
repo: oversteward
branch: fix/issue-464-small-tools
issues:
  - oversteward#464
  - oversteward#363
  - oversteward#602
session_kind: in-session-pickup
---

# Trajectory — A truthful refusal, a suite safe under a git hook, and a janitor that looks twice

## Context

Three small tool defects: the gaudi gate's docstring states a false invariant (OS#464),
two test files write to the repository of any git hook that runs them (OS#363), and the
scratchpad janitor goes red over processes withheld for a moment (OS#602). All three
still reproduced at master.

## Trajectory

**The gate (OS#464).** The issue offered two ways out: examine an extensionless Python
script, or refuse it and say why. gaudi itself examines nothing without the `.py`
suffix, so the first is not open to us. The gate still refuses, and now names the reason.
A test runs the real gaudi on such a script, so the day it learns to, the test says so.

**The hook environment (OS#363).** The issue asked for the variables to be cleared in two
files' helpers. A suite-wide clear covers them and every test written after them. It
runs when `tests/conftest.py` is imported, because one module draws its cases from
`git ls-files` while it is collected: with `GIT_DIR` set to a throwaway repository, 230
tests silently vanished from the collection. No fixture runs that early.

**The judgment call the issue asks to be recorded:** should a gate run the suite as a hook
would? Yes, a small one, inside the ordinary suite. A child pytest runs the two files with
every location variable naming a throwaway repository, and that repository must be
byte-identical afterwards. A second full run would cost minutes and prove no more.

**The janitor (OS#602).** A process of this user that withholds its files is read again,
up to five times a tenth of a second apart. One that has exited is not waited for, and
nor is a session manager, which is withheld on every read. One still withheld at the end
fails the run as before.

## What worked

- [tooling] Comparing the collected test IDs with and without the inherited variable, instead of only running the two named files — it found 230 tests that a hook would have skipped without a word

## What didn't  (cost: trivial)

- [tooling][trivial] The first test of the collection case named a module that reads no git while collected, so it stayed green with the fix removed → remedy: the mutant showed it, and the test now names the module that does
- [tooling][trivial] Failing runs left directories nobody could read, which pytest then warned about on every later run → remedy: a fixture restores the permissions whatever the outcome

## What was learned

- [tooling] A variable inherited from a git hook changes what is collected as well as what runs, and a shorter collection still exits 0 → promote: memory

## Tools

- `tests/conftest.py` [NEW] — clears `GIT_*` before anything under `tests/` is imported

## Open threads

- `shared/scripts/dev/` is not under this conftest: its test files are deployed to other repos and clear the variables themselves. All 451 pass with a decoy `GIT_DIR`.
- That a process is withheld because it is mid-exec is still inferred, not measured.
