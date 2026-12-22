---
date: 2026-12-21
repo: oversteward
branch: fix/issue-888-liveness-import-cycles
issues:
  - oversteward#888
  - oversteward#900
session_kind: in-session-pickup
reviewer: PASS findings=0 tokens=unknown
---

# Trajectory — break the liveness package's import cycles

## Context

`gaudi check src/ --severity error --exit-code` was red on `master` with four
DEP-001 errors, all inside `src/oversteward/liveness/`, so every pickup met a
red gate it had not caused (OS#888, filed again as OS#900). Two
`TYPE_CHECKING` imports closed the circles: `models.py` named `HeartbeatState`
from `heartbeat.py`, and `heartbeat.py` named `ProjectRef` from `check.py`.

## Trajectory

`Heartbeat`, `HeartbeatState` and `ProjectRef` are plain records, so they moved
into `models.py`, which already held the package's other shapes and imports
nothing from it. No new module, so no estate-map row changed. `check.py` still
exposes `ProjectRef`, and `heartbeat.py` both of its records, because each
module uses them; no caller changed.

Before writing a regression test, the CI step was run by hand on `master`:
`gaudi check .` exits 0 there with all four cycles present. Gaudi names modules
relative to the path it scans, so from the repo root the module is
`src/oversteward/...` and an `oversteward.*` import resolves to nothing. The
test therefore copies the package into a temporary source root and runs gaudi
there, with a planted back-import as the case that must be reported.

The machine restarted while the first reviewer launch was running, leaving a
0-byte capture. `check_verdict_capture.py` recorded it as a blind round (exit 3,
no usage to report), and one relaunch on the same input returned PASS with no
findings. The reviewer reported no token count; the harness counted 479,878
(387,294 of them cache reads, 4,718 output).

## What worked

- [tooling] Running CI's own gaudi command against the red baseline — it exited 0, which showed why the cycle had landed under a green CI and what scan path a test needs.
- [design] Moving the records to the module that already held the package's shapes — the names stayed importable from their old modules, so the change touched no caller.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [tooling][minutes] The first cheap test idea, gaudi on `src/oversteward/liveness` directly, exits 0 on the cyclic baseline — the scan path was not an import root, so no cycle could be seen → remedy: give the check a planted cycle it must report.

## What was learned

- [tooling] Point gaudi at the import root (`src/`), never at the repo root or a package, when DEP-001 matters — it resolves imports relative to the scan path and reports a clean tree otherwise → promote: memory.

## Tools

- `gaudi check` [used] — baseline, branch, and the two scan paths that cannot see the cycle
- `tests/liveness/test_import_direction.py` [NEW] — DEP-001 over the liveness package from an import root

## Open threads

- CI's `gaudi check .` cannot report an import cycle under `src/`; only a scan of `src/` does. Left out of this PR, which changes no workflow.
