---
date: 2026-12-18
repo: oversteward
branch: docs/estate-map-g5-seam-a
issues:
  - aigranthelper#3429
session_kind: in-session-pickup
duration: "20min"
reviewer: PASS findings=0 tokens=38000
---

# Trajectory — estate-map G5 records seam A

## Context

Liability G5 said AG's user signals live in AG tables and nothing exports them to GS. Read as written, the fix was an export. On 2026-12-17 Nathan ruled seam A for the match-signal epic (AG#3429): AG grades the signals and evaluates each match function itself, and only aggregate figures reach GS (GS#4488). No tenant row leaves AG.

## Trajectory

G5's text now records the decision and names both halves' tracking issues, so the liability no longer points a reader at a row export. The map was re-rendered, which changed AG's slice. `estate_map.py check` reports the same 13 findings with and without the edit: they come from map drift that predates it.

## What worked

- [process] Recording the ruling in the map in the same breath as the ruling, as the estate-map rule asks for direction decisions.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [process][hours] The map has drifted: 38 AG and 82 GS modules claimed by no capability, and 11 claimed paths no longer on the tree read → remedy: a map-maintenance pass of its own; out of scope here.

## What was learned

- [design] A liability's wording is itself a direction: "nothing exports them" read as "build an export" until a ruling said otherwise → promote: none.
