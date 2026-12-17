---
date: 2026-12-17
repo: oversteward
branch: feat/issue-893-north-star-cards
issues:
  - oversteward#893
session_kind: in-session-pickup
duration: 75min
reviewer: PASS-WITH-FINDINGS findings=1 tokens=70000 (harness usage 1474683)
---

# Trajectory — the dev, architect and reviewer cards look up a repo's north star from registry.yaml

## Context

OS#893: a repo's north-star vision reached a dev agent, the architect or the
adversarial reviewer only when the orchestrating session quoted it into a brief.
The orchestrating session ruled the shape: an optional per-context `north_star:`
key in `registry.yaml` (`doc:`, optional `scorecard:`), exactly as OS#891 later
reads it, declared for grantspider only, with a middle-layer reader. OS#892
(`North star:` issue line) and OS#891 (weekly review sweep) are the next PRs and
reuse the key and the reader.

## Trajectory

- Confirmed the cited doc exists on grantspider's `origin/staging` and that its
  §3 is "Seven Anti-Slop Principles" and §2 the success scorecard before citing
  either section in the grantspider-dev card.
- No registry schema validator or `src/oversteward/registry` module exists;
  `scripts/registry.py` reads the YAML itself. Put the reader in
  `src/oversteward/north_star/` (where OS#891 asks its sweep logic to live), and
  gave it its one consumer in this PR: `scripts/registry.py north-star <repo>`,
  exit 0 declared / 1 declares none / 2 unknown repo or malformed key. A
  present-but-malformed key raises rather than reading as "declares none".
- Did not declare `scorecard:` for grantspider: grantspider#4466, which builds
  the command, is still open, and a declared command that does not exist would
  turn OS#891's sweep red on day one. The registry comment says when to add it.
- The architect card's read-only hook refuses every interpreter, so the
  architect reads the `north_star:` key with grep instead of running the
  lookup; the reviewer and the grantspider-dev agent run the lookup.
- The reviewer's input carries no PR body, so the issue's "unless the PR body
  names the path it retires" could not be checked as written. Catalogue entry
  16 instead accepts the retirement named in the issue or the diff (a
  docstring, the trajectory note), and the grantspider-dev card tells the
  author to put it in the trajectory note as well as the PR body.
- The volatile-facts card test flagged two phrasings in entry 16 ("Two of them
  are review checks", "exit 1 means the repo"): a spelled or digit count before
  a countable noun. Reworded both.
- `estate_map.py check` showed the new module as an oversteward orphan;
  `os.registry` now claims the file. The other 13 findings reproduce unchanged
  on an `origin/master` baseline worktree (AG/GS paths this diff does not touch).

## What worked

- [design] Putting the reader beside the CLI that consumes it in the same PR — the helper has a caller from day one instead of waiting for OS#891, so nothing ships unwired.
- [tooling] A by-file mutation script over the reader and the CLI (15 mutants) and over the card pins (6 mutants) — every mutant I wrote was killed by a named test, read from the FAILED list rather than the exit code.
- [process] Comparing `estate_map.py check` findings line-for-line with an `origin/master` baseline worktree — separated the one new orphan from 13 inherited findings in a single diff.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [process][minutes] The issue's reviewer check keyed on the PR body, which the assembled review input never contains — the reviewer could not have applied it as written → remedy: entry 16 accepts the issue or the diff, and the dev card asks for the retirement in the trajectory note.
- [process][minutes] Round 1 (PASS-WITH-FINDINGS) found a `pin`: the CLI's `scorecard=` line had no test, because no repo declares a scorecard yet and my mutant list followed the reader's branches, not each printed line → remedy: a mutant per output line of a CLI, including lines only an optional key reaches; fixed with two tests (deleting the line, printing it unconditionally).
- [tooling][trivial] The volatile-facts card guard flagged "exit 1 means the repo" as an inventory count — a numeric exit code followed by a countable noun reads like a count → remedy: none; reword the sentence.

## What was learned

- [design] A card rule that asks a reviewer to check a document must name a document in the review input — the PR body is written after review, so a check keyed on it can never fire → promote: doctrine.
- [design] An optional registry key that is present but malformed must raise, not read as absent — a misspelt sub-key otherwise switches the behaviour off silently → promote: none.

## Tools

- `scripts/registry.py north-star <repo>` [NEW] — prints a repo's declared north-star doc and branch.
- `scripts/estate_map.py check` [used] — coverage orphan for the new module.
- `scripts/estate_map.py render --write` [used] — re-render after the map edit.

## Open threads

- grantspider#4466: once its scorecard command merges, add `scorecard:` to grantspider's `north_star:` block.
- OS#892 adds the `North star:` issue line the grantspider-dev card already reads; OS#891 adds the weekly review sweep over the same key.
