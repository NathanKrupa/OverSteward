---
date: 2026-12-22
repo: oversteward
branch: fix/issue-873-small-sweeps
issues:
  - oversteward#873
  - oversteward#364
  - oversteward#275
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=2 tokens=unknown (harness: 133347 cache-write, 560185 cache-read, 8459 output)
---

# Trajectory — Issue titles on one line, hook registration left to the operator, a bootstrap that keeps its driver

## Context

Three small leftovers: the grokbot sweep printed issue titles as GitHub returns them
(OS#873), dispatch agents had twice hung while registering a hook (OS#364), and the
documented bootstrap removed the database driver `/pipeline-status` reads with
(OS#275).

## Trajectory

**Titles.** Issue titles now go through the function task titles already used, and a
line under the headline says they are data to judge. It prints only when an issue is
listed, so the quiet output is unchanged. Whether GitHub can return a title holding
a line break is still unmeasured; the sweep no longer depends on the answer.

**Hook registration.** The playbook forbids the write by any tool and tells the agent
to stop and hand the operator the exact JSON. The dispatch preflight searches the
issue text, so the step is left out of the brief before an agent meets it. The
corpus entry the issue asks for already exists in Fiscus, so nothing was written
there.

**Bootstrap.** The `dev` extra now includes the `vintner` extra. That is one line, and
it covers every place that names the command, CI included; the other option meant
changing the command in four places. `uv lock` rewrote only the lockfile, by two
lines, and the shared environment's package list was the same before and after.

**Review.** One round, two findings, both fixed on this branch. The playbook told an
agent to stop even when its brief had already given the step to the operator, which
would have undone the preflight; it now finishes, merges and reports the JSON. The
search pattern had parts no test measured and missed ordinary wordings of the same
request; each part now has a sample line.

## What worked

- [tooling] Running the preflight's own search pattern, read out of the skill text, against sample acceptance lines — the document and its test cannot drift apart

## What didn't  (cost: trivial)

- [process][trivial] The first bootstrap test read only the lockfile, so removing the driver from `pyproject.toml` alone left it green → remedy: test the file a person edits as well as the file generated from it
- [process][moderate] Two rules written for the same step in two documents contradicted each other, and each one's test passed → remedy: read a new rule once from the side of an agent that has followed the other document first

## What was learned

- [functional] An extra that includes another extra of the same project resolves inside the lockfile, so one documented command can stay short while its contents grow → promote: none

## Tools

- `uv lock` [used] — updates the lockfile without touching an environment

## Open threads

- `/pipeline-status` was not run after a fresh bootstrap: that needs `uv sync`, which rewrites the shared environment.
