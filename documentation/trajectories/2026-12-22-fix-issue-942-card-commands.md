---
date: 2026-12-22
repo: oversteward
branch: fix/issue-942-card-commands
issues:
  - oversteward#942
  - oversteward#945
  - oversteward#580
  - oversteward#857
  - oversteward#773
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=3 tokens=unknown (harness: 183887 cache-write, 1535829 cache-read, 17052 output)
---

# Trajectory — The cards prescribe commands an unattended agent can run

## Context

Five issues, one cause: a card or the playbook told an agent to run something that
fails, that is refused, or that hits another agent's process.

## Trajectory

**`gh … view` (OS#942).** Without `--json`, the installed gh exits 1 on a Projects
(classic) error, with or without `--comments`, in every repo tried. Four documents
prescribed that form. A test now reads every card, skill and reference for it.

**The env file (OS#945, OS#773).** aigranthelper's gate scripts were read, not run:
running them needs that repo's bench, which its own session was using. `make verify`
supplies its own stub for the one setting with no default and takes the database URLs
from `bench.py`; the bare pytest command needs only that stub. The playbook's step 9.5
prescribed the same env-file form for every repo, with a recipe for copying the file
into a worktree, so it changed too.

**Stopping a gate by name (OS#580).** The rule went into `check_destructive_command.py`,
which is already registered, rather than a new hook that would have to be. It is
registered in OverSteward only, so the cards say where it refuses and where nothing does.

**Semgrep in the lite gate (OS#857).** An existing test already compares the make
targets in the doctrine with the ones the cards run, so both had to move together.

## What worked

- [process] Scanning every document for the forbidden form instead of the ones the issues named — it found two more that prescribed it
- [functional] Reading the other repo's gate script and CI workflow side by side — both name the same short list of settings, which settles the question without a run

## What didn't  (cost: minutes)

- [process][minutes] A Python script that writes a regex into another file turned `\b` into a backspace character, and the hook then matched only one of its four names → remedy: hold replacement text holding a backslash in a raw string; the refusal fixtures caught it, one per name
- [process][minutes] A scanner for a forbidden command knew one spelling of it: a quoted issue number and `.` for `source` both passed → remedy: list the shell's synonyms and quotings as fixtures before writing the pattern
- [process][trivial] New card prose named the full gate ahead of the findings step, which the card tests refuse → remedy: run `tests/test_agent_cards.py` after any card edit, prose included

## What was learned

- [functional] The hook reads a top-level heredoc's body as commands, and one inside `"$(cat <<…)"` as data; a new rule inherits that → promote: none
- [process] A card that names a hook as the control must say where that hook is registered, or it promises a refusal that never comes → promote: none
- [process] That no command loads a file is not that no gate reads it: code can look in its parent directories, and a worktree sits beneath its primary checkout → promote: none

## Tools

- none beyond the usual gates

## Open threads

- The cards reach both Claude homes only by the shared deploy, which this work did not run
- No product repo registers the destructive-command hook yet (OS#192)
