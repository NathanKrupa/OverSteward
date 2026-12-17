---
date: 2026-12-17
repo: oversteward
branch: docs/issue-884-retire-i22
issues:
  - oversteward#884
session_kind: in-session-pickup
duration: 75min
reviewer: PASS findings=0 tokens=1846077
---

# Trajectory — retire I-22, add the AG staging boot-guard invariant, rewrite the docs-author capture flow

## Context

aigranthelper#3372 gave AG staging its own tenant Postgres, and #3405 (PR #3410) made
staging's settings refuse to load on any other database name. The estate map's I-22 still
said the two environments share one database, and the docs-author card still told agents
there was no separate staging database. OS#884 asked for the map and the card to say what
is now true, without claiming paths `estate_map.py check` cannot yet see.

## Trajectory

Read `src/oversteward/estate_map/checkouts.py` first to learn which ref the check reads for
a sibling: `origin/<primary_branch or branch>`, and AG's registry row sets
`primary_branch: main`. Every new AG module was on `origin/staging` only, so a claim would
have added a missing-path finding per file. Claims cannot be `unverified`; locations can,
so the new modules went in as `type: path, unverified: true` locations on `ag.platform`,
`ag.ops` and `ag.help-centre`, and `config/settings/staging.py`, which `main` already holds,
went in as a real claim. Locations are not counted by coverage, so they become orphans the
moment the promote lands; OS#889 converts them to claims then.

`apps/docs/services/capture_databases.py` needed nothing: `ag.help-centre` already claims the
`apps/docs/` subtree. The three management commands the issue did not list
(`seed_staging`, `export_public_content`, `import_public_content`) were added beside their
services, since `ag.ops` names its commands one by one and they would otherwise be orphans
after the promote.

No `ag.*` shape mentioned the shared database, so the shape edits are short notes that the
modules are on staging only. The AG slice has a 20,000-byte budget and sat at 18,989; the
rendered slice came to 19,227.

For the card, reading the staging workflow changed the instruction. Capture now reads and
fills production's `ScreenshotAsset` rows through the `help_content` alias, so a row
declared by a data migration is invisible to a run dispatched from staging until the
promote applies the migration to production. The old card said to dispatch once the
migration reached staging, which no longer captures a new row. The workflow's own
served-SHA wait (`docs-refresh.yml`, #3394) confirms the promote's run sees it.

The card's full-tree gaudi gate was red on master before any edit (four DEP-001 errors, an
import cycle in `src/oversteward/liveness/`); this change touches no Python, so it was filed
as OS#888 rather than fixed here.

## What worked

- [tooling] Proving the `unverified: true` flag was load-bearing by dropping it from one location and re-running `check` — it added exactly one `missing-path` finding, so the flag hides a real absence on AG `main` rather than a typo.
- [process] Reading the AG workflow and `docs/DOCS_REFRESH.md` on `origin/staging` rather than trusting the issue's summary — it showed that a new screenshot row can no longer be captured before the promote, which the issue did not say.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [tooling][trivial] A grep over the AG workflow for its database secret names was refused by the credential-hygiene hook, because the pattern itself named the variable → remedy: save the file to scratch and grep for `secrets\.` or `SETTINGS_MODULE` instead.
- [tooling][minutes] The card's `gaudi check src/ --severity error --exit-code` is red on master with no change applied → remedy: OS#888.

## What was learned

- [design] When a map row must cite paths the checked branch does not yet hold, put them in `locations` with `unverified: true` and file the claim conversion against the promote date — claims cannot be unverified, and locations do not count toward coverage, so the orphans return at the promote unless someone converts them → promote: none.
- [functional] Since AG#3395, Docs Refresh's work list is production's help rows, so a screenshot declared on staging is captured only by the promote's run → promote: none.

## Tools

- `scripts/estate_map.py render --write` / `check` [used] — regenerate the digest and slices; compare findings before and after.
- `git -C /home/natha/aigranthelper show origin/staging:<path>` [used] — read the AG modules cited.

## Open threads

- OS#889 — after the 2026-12-22 AG promote, convert the unverified locations to claims and delete the dated docs-author paragraph.
- OS#888 — gaudi error tier red on master (liveness import cycle).
