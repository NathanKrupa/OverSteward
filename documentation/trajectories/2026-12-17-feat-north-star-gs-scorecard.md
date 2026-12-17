---
date: 2026-12-17
repo: oversteward
branch: feat/north-star-gs-scorecard
issues:
  - oversteward#891
  - grantspider#4466
session_kind: in-session-pickup
duration: 40min
reviewer: PASS-WITH-FINDINGS findings=1 tokens=62000 (harness usage: output 8591, cache read 1645259, cache creation 102567)
---

# Trajectory — the weekly north-star review measures GrantSpider

## Context

OS#891 built the weekly north-star review and left grantspider's
`north_star.scorecard` undeclared until grantspider#4466 shipped the command.
That command reached GrantSpider's `main` in the 2026-12-17 promote, so this
change declares it, and claims in the estate map the GrantSpider modules that
the same promote added.

## Trajectory

- Read `oversteward.north_star.sources.ScorecardCli`: the command is
  `shlex.split`, its first word is swapped for `<local_path>/.venv/bin/<word>`
  when that file exists, and it runs with `cwd=local_path`. The orchestrator's
  string `grantspider dev north-star-scorecard --json --voyage-usd-per-mtok 0.02`
  needed no adjustment.
- `estate_map.py check` gave 14 findings against the 13 the orchestrator
  measured before the promote. Diffing the promote's merge commit against its
  first parent named the 21 modules it added and the one it deleted
  (`embedding_stale_reembed.py`), which was the 14th finding as a missing path.
  Claimed 20 orphans across irs-ingestion, grant-records, giving-stats,
  embeddings-search, data-quality and safety (`models/foundation_grant_rollups.py`
  was already covered by the `models/` claim), and dropped the dead claim.
- A directory claim for `services/embeddings/` was refused as `explicit-only`;
  listed the eight files instead.
- The first proof run with a scratch HOME read GrantSpider as COULD NOT READ:
  the scorecard's `unit_economics` row reads `~/.claude/projects`, which a
  scratch HOME lacks, and an unreadable row exits 1. A scratch HOME holding a
  symlink to the real projects directory measured all seven rows.
- The full suite went red on `test_an_undeclared_scorecard_prints_no_scorecard_line`,
  which used the live registry's grantspider as its "no scorecard" case. Made it
  hermetic and added a pin on the live grantspider command; three mutants each
  killed.
- The reviewer's single `doc` finding: CLAUDE.md still said the scorecard would
  follow. Fixed in the same branch.

## What worked

- [tooling] Diffing the promote's merge commit against its first parent to list added and deleted modules — it separated the promote's new orphans from the 82 older ones exactly, so nothing pre-existing was claimed by accident.
- [process] Running the real sweep end to end with a scratch HOME — it surfaced a HOME dependency in the producer that no fixture would have.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [tooling][minutes] A test used the live registry's grantspider as its example of a repo without a scorecard, so declaring the scorecard turned it red — a test about CLI behaviour depended on a fact about live config → remedy: CLI behaviour tests build a tmp registry; only declaration pins read the live one.
- [functional][minutes] A scratch HOME made GrantSpider's scorecard unreadable, because one row reads `~/.claude/projects` → remedy: link the real projects directory into any scratch HOME used for this proof.
- [process][trivial] The doctrine paragraph in CLAUDE.md promising the future scorecard was missed until review → remedy: when a change makes a "follows once X ships" sentence true, `git grep` for "once" and the issue number.

## What was learned

- [process] When a config change makes a promised future true, grep the doctrine for the promise — "follows once <issue> ships" sentences go stale silently → promote: none.
- [functional] The north-star sweep exits 2 while any declared repo is due without a scorecard, even when another repo measured — a mixed estate never reads as exit 0 → promote: none.

## Tools

- `scripts/north_star_review.py` [used] — end-to-end proof against production GrantSpider, with a scratch ledger.
- `scripts/estate_map.py check` / `render --write` [used] — orphan claims; the renders did not change.
- `scripts/review/assemble_review_input.py` + adversarial reviewer [used] — one round, PASS-WITH-FINDINGS.

## Open threads

- aigranthelper declares a north star with no scorecard, so the weekly sweep exits 2 until AG ships one.
- GrantSpider still has 82 orphan modules against a floor of 2. They were there before the promote and are out of scope here.
