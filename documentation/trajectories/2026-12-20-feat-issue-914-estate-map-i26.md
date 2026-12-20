---
date: 2026-12-20
repo: oversteward
branch: feat/issue-914-estate-map-i26
issues:
  - oversteward#914
session_kind: in-session-pickup
duration: 60min
reviewer: PASS findings=0 tokens=unknown
---

# Trajectory — estate map records GS's data layers as I-26; four stale clauses come out

## Context

OS#914 records Nathan's 2026-12-19 ruling on GrantSpider's three data layers and
its organization root as invariant I-26 on gs.research-schema and gs.ontology.
It was blocked on GS#4531, whose PR put the data-architecture page, the
table-layer manifest and its test on GS `staging`. Adding I-26 pushes the
GrantSpider slice over its 20,000-byte budget, so the same PR removes four
clauses that the latest GS and AG promotes made stale, and corrects two rows
that were wrong. The `grantspider-dev` card stops counting the anti-slop
principles, since GS now has eight of them.

## Trajectory

- Read the GS page, manifest, checker and test on `origin/staging` before
  writing the invariant, and confirmed the "test-enforced" clause against
  `test_every_table_names_its_layer`, and the gs.ontology sentence (three of
  nine July entities built, none for an organization) against
  `ontology/entities/` on both GS refs and the July design's entity table.
- Re-verified each stale clause on origin before removing it: no
  `llm_judge.py` on GS `main`; the one import from `enrichment_apply` in a
  gs.website-resolution module takes two constants and `record_slot_status`,
  while the cohort clause comes from `funder_cohorts`; GS and AG `main` each
  carry `guard_promote_ci_red.py`, its `settings.json` registration, and
  `HEAD^1` with `ci-red-alert` in `ci.yml`.
- Counted `expected_view_columns()` at GS `origin/main` by importing an
  extracted copy of its `src/` from the session scratchpad: 51.
- Card test first: changed the pinned phrase, saw it red against the unedited
  card, then edited the card.
- Map: added I-26 and the two `current_shape` sentences, rendered, and saw
  `test_every_slice_is_current_and_within_budget` red on the budget (20,280
  bytes). Applied the removals and corrections, re-rendered: 19,979 bytes, green.
- `estate_map.py check` at `origin/master` and at the branch both report the
  same 13 findings; none is on a row this PR touches.
- Adversarial review, round 1 at `f54cf72`: PASS, 0 findings. The reviewer
  reported `tokens: unknown`; the harness counted 35 input, 106,220
  cache-creation, 1,758,472 cache-read and 8,043 output tokens.

## What worked

- [process] Re-reading each "stale" clause on origin before deleting it — the issue named the checks, and each took one `git ls-tree` or `git show`, so the deletions rest on a reading, not on the issue's word.
- [tooling] Diffing `estate_map.py check` findings against an `origin/master` baseline worktree — the check exits 1 on 13 findings already on master, so only the delta says whether this PR added one.
- [tooling] Counting GS views by importing a `git archive` of `origin/main` from the scratchpad with GS's own venv — it measured the ref without touching another lane's primary checkout.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [tooling][trivial] The repo's gaudi error gate exits 1 on master from the liveness import cycles already tracked as OS#900 and OS#888 — a docs-only PR cannot clear it → remedy: none here; this PR touches no `src/`, so the gated tree equals master's.

## What was learned

- [design] A capability whose claim is a directory hides stale module names in its prose from `estate_map.py check` — the check verifies claimed paths, not paths a `current_shape` sentence mentions, so gs.ontology still names a module GS removed → promote: none.
- [process] When a slice sits at its byte budget, the PR that adds a row should pay for it by removing clauses a promote made stale — the budget test turns "this text is out of date" into a cost the author must settle in the same diff → promote: none.

## Tools

- `scripts/estate_map.py render --write` [used] — re-render the digest and every slice
- `scripts/estate_map.py check` [used] — findings delta against `origin/master`
- `scripts/dev/worktree_doctor.py teardown` [used] — remove the baseline worktree

## Open threads

- OS#916: gs.ontology `current_shape` still names `types/website_resolution.py`, which is not on GS `main`.
- The new GS files (page, manifest, checker, test) get no claim or location until the next GS promote puts them on `main`, where the check reads.
