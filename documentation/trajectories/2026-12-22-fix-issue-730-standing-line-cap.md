---
date: 2026-12-22
repo: oversteward
branch: fix/issue-730-standing-line-cap
issues:
  - oversteward#730
  - oversteward#501
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=2 tokens=unknown
---

# Trajectory — Standing Orders refuse at the loader's line cap and name what to demote

## Context

The Standing Orders renderer refused a layer over 25,000 bytes but not one over
200 lines, and the loader cuts at either (OS#730). When it did refuse, the dream
skill said nothing about what to do, so an unattended run chose its own trims
(OS#501).

## Trajectory

The line gate went through the refusal the byte gate already used. Lines are
counted as newlines: the loader's own warning had put a 201-line file's cut at
line 201, so the closing newline does not start another line.

The refusal now lists ten demotion candidates. Rendering the live store, read
only, settled one design question: 37 of its 191 entries are Graveyard entries,
and `superseded_by` outranks `tier`, so a listed corpse would have sent the run
round the loop with nothing changed. They are left out, and a layer made only of
them says that it has no candidate.

The skill gained the issue's four rules, plus the three things a headless run
needs to act on them: the demoted note goes into `written_paths` or finalize does
not commit it, the reasons travel in `--message`, and a note another session is
editing is passed over.

The reviewer found that a standalone `supersede` refused by the new gate kept the
run lock, and that a second try did not release it. I had written that down as an
open thread; the line gate made it reachable on the live store, so it was fixed
here. It also found the candidates' byte counts pinned only on ASCII text.

## What worked

- [functional] Rendering the live store read-only through the changed code — it measured 24,986 bytes and 209 lines, so only the line gate would refuse the next run.

## What didn't  (cost: trivial)

- [tooling][trivial] The new CLI test failed because the argument helper rewrites `results.json` as it builds the arguments, and the first mutation run counted that standing failure as a kill on every row → remedy: run the unmutated suite green before reading any kill

## What was learned

- [design] A refusal that recommends an action must check the action works on each thing it lists — a Graveyard entry ignores the tier the message says to set → promote: none
- [process] A leak a change makes newly reachable belongs to that change, even where the leaking lines are older → promote: none

## Tools

- `scripts/dream.py cycle finalize` [used] — against temp stores only

## Open threads

- `cycle drain` still releases its lock only on success, so a drain that raises keeps it.
