---
date: 2026-12-17
repo: oversteward
branch: feat/ag-north-star
issues:
  - aigranthelper#3415
session_kind: in-session-pickup
duration: "20min"
---

# Trajectory — declare AI Grant Helper's north star in the registry

## Context

Nathan asked that AG work stay tied to its new North Star the way GrantSpider's
does. GrantSpider gets that from one `north_star:` key on its registry context
(OS#893): the architect, dev and reviewer cards and the dispatch preflight all
find the vision doc through `scripts/registry.py north-star <repo>`. AG's
vision doc landed on its `staging` branch first, so this key never names a
missing file.

## Trajectory

Read how GrantSpider is wired before proposing anything for AG: the docs under
`docs/designs/`, `AGENTS.md` §6, the registry key, the four tracking epics and
the `backlog-frozen` label. The registry key is the only part that lives in
OverSteward; the rest is AG's own PR. The declaration mirrors GrantSpider's,
including the comment, and leaves `scorecard:` out until AG has a command that
prints its seven rows.

## What worked

- [process] Reading GrantSpider's whole wiring before scoping AG's — the registry key turned out to be the single switch the cards read, so AG needed one line here, not new card text.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [tooling][trivial] Nothing in OverSteward's tests checks that a declared vision doc exists on the repo's branch — a key merged before its doc would point every card at a missing file → remedy: merge order (the doc first); a check that reads the doc at `branch` would make it a control.

## What was learned

- [process] Land a repo's north-star doc on its integration branch before declaring it in the registry — the lookup reads the doc at the context's `branch`, and no test checks the file exists → promote: none.

## Tools

- `scripts/registry.py north-star aigranthelper` used — confirmed the declaration resolves (`branch=staging`, the doc path).

## Open threads

- AG scorecard command, then `scorecard:` on this key.
