<!-- Generated from estate-map.yaml by `scripts/estate_map.py render --write`. Do not edit by hand: a test compares this file with a fresh render. -->

# Estate map — aigranthelper

**North star.** Provide A+ grant-writing tools to the servants of the poor: the food pantries, parishes and small charities who work on shoestring budgets and are not grant experts. It is not about the money; it is about the people.

This repo's share of OverSteward's `estate-map.yaml`. A wrong row is fixed in the map, never here.

## Capabilities (`id` · status · purpose, then current → target shape)

Each current shape is its first sentence; the full measurement is in the map.

- `ag.research` · live · Research reads: the read-only mirror of GS's research schema and the plumbing every research read goes through.
  - 40 modules, 8,457 lines; 72 feature PRs touched them in 90 days. → `services/__init__.py` and `constants.py` split along capability lines: search into ag.funder-search, indexability and hub lists into ag.search-indexing, page constants into ag.funder-pages. This capability keeps the mirror, the router and the read primitives.
- `ag.funder-search` · live · Funder search and match scoring: keyword, semantic and hybrid search, Typesense with a Postgres fallback, and funding-fit scoring.
  - 24 modules, 3,993 lines; 10 feature PRs in 90 days. → hold
- `ag.funder-pages` · live · Funder pages: foundation and federal-grant profiles, the search pages, the county agency ladder and agency pages, state, sector, city and county hubs, and each state's city and county directories.
  - 44 modules, 12,128 lines; 63 feature PRs in 90 days. → Thin views over research services: views parse the request, call one service per page, and render. Profile and gov-detail context assembly moves into services; the copied cache-control helpers give way to one in `apps/core/cache_headers.py`. The county ladder opens on a focus question and lists every level, with the role chips kept as a second filter; county pages stay noindex until Nathan rules the ladder filled out; state pages are the later indexing test (epic GS#3764). Every funding body gets its own page at `/gov/agency/<st>/<slug>/`, `us` for a federal body (Nathan, 2026-11-18): currently open and past opportunities, who funds it, the area it serves and how to get its notices, later its verdict and profile. The county ladder is the index that links to those pages, which stay noindex until Search Console and Nathan rule otherwise.
- `ag.search-indexing` · live · What Google may index and how it learns of it: sitemaps, the indexability tier, IndexNow, URL Inspection sweeps and the indexation experiments.
  - 29 modules, 5,726 lines; 30 feature PRs in 90 days. → hold
- `ag.edge` · live · The Cloudflare edge: Cache-Control headers and cache rules, purges, the warmer, the origin lock and the Web Bot Auth key directory.
  - 18 modules, 2,196 lines; 14 feature PRs in 90 days. → One anon/authed Cache-Control helper in `cache_headers.py` that every public view calls (L-AG-5).
- `ag.landing-pages` · live · Conversion pages: the CMS-edited home page, its try-it widget and walkthrough recorder, and the /grants-for/ lead pages.
  - 21 modules, 5,506 lines; 18 feature PRs in 90 days. → hold
- `ag.home-ab-testing` · live · A/B testing on the home page, the estate's experiment surface: hashed arms at the edge, GA4 reads, a per-arm report.
  - 4 modules, 1,281 lines, plus the `edge/home-arm/` Worker; 3 feature PRs in 90 days. → hold
- `ag.pipeline` · live · The grant pipeline: programs, saved funders, contacts, applications, awards and deadlines, and the dashboard over them.
  - 44 modules, 10,420 lines; 54 feature PRs in 90 days. → Thin views over pipeline services: the ORM reads and the dashboard and funder-card assembly move into `services/` (where `dashboard.py` and `pipeline.py` already live); views parse, call, render.
- `ag.reporting` · live · Post-award compliance: reporting requirements, deadlines and reminders, iCal export, and the weekly org digest.
  - 33 modules, 3,170 lines; 13 feature PRs in 90 days. → hold
- `ag.matchmaker` · live · Match quality measurement: impression and interaction telemetry, self-reports, golden labels and offline evals.
  - 33 modules, 5,175 lines; 6 feature PRs in 90 days. → hold
- `ag.studio` · live · Grant Studio: AI-assisted drafting with versioned drafts in B2, question workshops and QA checks; Anthropic, Gemini, OpenAI via one module.
  - 52 modules, 8,067 lines; 21 feature PRs in 90 days. → hold
- `ag.accounts` · live · Accounts: multi-tenant organizations, consultants, magic-link sign-in, onboarding and account deletion.
  - 57 modules, 10,871 lines; 56 feature PRs in 90 days. → hold
- `ag.billing` · live · Billing: Stripe via dj-stripe, plans and plan switches, passes, gifts and trials, renewal and beta notices.
  - 33 modules, 8,353 lines; 50 feature PRs in 90 days. → hold
- `ag.platform` · live · Request plumbing every app shares: tenancy middleware, role and lapsed-access enforcement, internal auth, abuse guards, storage.
  - 30 modules, 3,048 lines; 29 feature PRs in 90 days. → The 13 copied check-in pairs move onto `cron_checkin.py` (L-AG-4); the tables in `models.py` move to the apps whose capabilities own them.
- `ag.notifications` · live · Notifications and mail: routed notification channels, the staging allowlist, and the mail outbox with its drain.
  - 10 modules, 1,494 lines on main (2026-11-16): the outbox and its drain, Resend open and click tracking (AG#2664), the stepped-sequence proofs (AG#2708), and the consultant's per-client email switch. → hold
- `ag.ops` · live · Operator surface: the ops dashboard and experiment tracker, `/internal/ops/` reports and verdicts, the load test, DB backup and scratch.
  - 24 modules, 2,523 lines; 10 feature PRs in 90 days. → hold
- `ag.acquisition-analytics` · live · Acquisition measurement: GA4 server-side events, first-touch attribution, the signups-from-funder-pages KPI, the GEO probe.
  - 7 modules, 1,045 lines; 6 feature PRs in 90 days. → hold
- `ag.feedback` · live · Feedback: in-app bug reports, visitor data corrections exported to GS, and captured email leads.
  - 13 modules, 1,510 lines; 12 feature PRs in 90 days. → hold
- `ag.telemetry` · live · Telemetry: one emit() for page, auth and billing events, the pipeline-history JSONL, its B2 archive, and the JWT pull Fiscus reads.
  - 19 modules, 1,659 lines; 5 feature PRs in 90 days. → hold
- `ag.worldmodel` · live · Customer world model: belief-shaped state, goals and context assembled on demand, over an append-only event spine.
  - 14 modules, 786 lines; 3 feature PRs in 90 days. → hold
- `ag.help-centre` · live · The help centre: DB-backed articles written as PR-gated drafts by the docs-author agent, with captured screenshots and drift checks.
  - 33 modules, 5,112 lines; 30 feature PRs in 90 days. → hold
- `ag.dev-gates` · live · AG's gates and release tooling: make verify, test settings, CI ratchet counters, the promotion check, the GS pin bump.
  - 7 modules, 1,251 lines, living in `apps/core/` beside product code; 4 feature PRs in 90 days. → hold
- `ag.search-acquisition` · live · Google Search as AG's first customer: the indexable funder-page corpus, offered by sitemap and judged by Search Console.
  - Last measured for epic OS#421 (2026-08-31): indexed pages fell from 66,010 (Jun 11) to 1,605 (Aug 20), and 30 of 40 sampled pages among the 7,108 enriched pages then in the sitemap were unknown to Google. → Every enriched funder page fetched by Google and its indexation read weekly; the indexable set grows by fixing the crawl, never by shrinking it (Nathan, 2026-10-30).
- `ag.search-measurement` · live · Judging shipped pages by Search Console, Bing Webmaster and GA4 through the CLIs: indexation sweeps, per-arm reads, funnel events.
  - Sessions read GSC and GA4 through `wphelper gsc` and `wphelper analytics`, never an MCP server (cli-connection-standard.md). → hold
- `ag.page-red-teaming` · building · Gemini red-teams a page shape before it is built, on static design-bench renders judged under the rater and seeker rubrics.
  - OverSteward's half shipped (#422, #423, #427). → AG#1858 closed, so every page-shape PR publishes a bench render and carries a judge verdict before it ships.

## Seams

- S-1 grantspider → aigranthelper (data): AG reads the research DB through **`ag_research.*` views and functions** (35 unmanaged `_v` models on AG `staging`, 34 on `main`, of the 44 views GS's manifest exposes; 28 of them, 27 on `main`, have a runtime reader, and the other 7 are declared and migrated but read only by tests; plus search/match SQL functions), connecting with the read-only `ag_research_reader` role. Nine documented base-table reads remain, each tagged `READS-BASE-TABLE:`. `grantspider.ontology` supplies one type (`NteeCode`) and is not the read path
- S-2 grantspider → aigranthelper (code): AG pins GS by SHA (`requirements.txt:463`, matched by `research_schema.lock`) and imports `grantspider.models`, `connectors.b2_storage` and `services.db_backup` at runtime. A push to GS main fires `repository_dispatch: gs-master-bump`; AG's bump workflow rejects non-`refs/heads/main` refs and force-updates one draft PR onto AG `staging`
- S-3 grantspider → aigranthelper (schema drift): AG CI diffs `_generated.py` against GS `schema/research.sql` at the locked SHA. `_views.py` is not checked (G1)
- S-4 aigranthelper → grantspider: Visitor data corrections: AG serves export + ack at `/internal/corrections/`; GS pulls them into pinned overrides
- S-5 wphelper → aigranthelper, ai-assistants: Connector library: AG pins it by SHA (`requirements.txt:472`) for IndexNow + GSC; ai-assistants depends on it but still duplicates WP REST/FTP (L-AA-1)
- S-6 oversteward → all repos: `registry.yaml`; `shared/` deployed to both `~/.claude` homes; the dev family by sow PRs. In OverSteward the deployed side is symlinks, elsewhere copies
- S-7 aigranthelper → fiscus: Paginated NDJSON telemetry at `GET /internal/telemetry/`, RS256 JWT
- S-9 pickup repos → fiscus: `andon`-labelled issues → `shared/andon.jsonl`. **The aggregator is a stub that only echoes** (L-FI-1)
- S-12 aigranthelper → oversteward: `/internal/ops/reports/` read and `/internal/ops/verdicts/` write, bearer tokens
- S-15 Grokbot → marketing-manager (issues): Grokbot (mm.grokbot-outreach) files GitHub issues under the `grokbot` label in the dispatch-target repo that owns the problem (aigranthelper and marketing-manager so far), for a defect that needs a code change; conversation goes through CRM tasks instead (S-16, Nathan 2026-12-10). The grokbot sweep (os.session-sweeps) lists the open ones across every dispatch target, and a session records a verdict on each: fixed, moved, or answered. The CRM's send-cap check, once built, files under the same label in marketing-manager

## Invariants

- I-4: aigranthelper never writes the research DB: read-only Neon role, and the DB router's `allow_migrate` returns `False` for every research label unconditionally (AG `apps/core/db_router.py:34-46`, `config/settings/base.py:283`)
- I-5: AG copies of producer fields declare Snapshot or Cache at definition. Partly kept: `foundation_name`/`grantor_name` copies are labelled; `FunderRelationship.accepts_unsolicited`, `typical_award_range_*`, `application_deadline` are not (AG `apps/pipeline/models.py:136,154-157,545,696,749`; data contract §3)
- I-6: Data-contract §7 fields are not removed/renamed/re-meant without the §8 dual-write procedure (data contract §7-8)
- I-9: wphelper is the canonical connector home; other repos import rather than duplicate. **Violated by ai-assistants** (L-AA-1). Exception (Nathan): GS hosts the Voyage connector (wphelper `src/wphelper/`; memory `project_wphelper_is_connector_home`)
- I-16: Required CI checks are mostly off, by design: null on AG main/staging, GS main/staging, OverSteward master, fiscus main. **Exception:** gaudi main requires lint/security/test. GS `ci` is a post-merge watchdog and so is AG `ci.yml`, not a gate: on a PR each checks out the test merge (`github.sha`), diffs from its first parent (`HEAD^1`), and keeps `HEAD_SHA` on the PR head only where `ci-red-alert` names the run to `ci_red.py`; a red run files a `ci-red` issue. That shape is on `staging` in both repos (GS#3707, AG#2848); `main` gets it at the next promote (GitHub branch-protection API, 2026-10-31; GS main/staging re-read 2026-11-05 after the staging requirement was removed (GS#3525); GS and AG `origin/staging:.github/workflows/ci.yml`, read 2026-11-13)
- I-18: `grantspider.ontology` must not import `services`, `connectors`, `cli`, `orchestration` — lint + pre-commit (GS `scripts/lint/check_ontology_imports.py:41`, `.pre-commit-config.yaml:64-72`)
- I-19: AG production pins only GS `main` SHAs, via the human-gated draft bump PR (§2) (GS `notify-ag-on-main.yml`; AG `bump-gs-pin.yml:79,212`)
- I-20: `main ⊆ staging` in **both** GS and AG; back-merges are true merges, never squash. Each repo's `divergence-watchdog.yml` (push + daily 13:00 UTC) fails and files an issue on divergence (GS and AG `.github/workflows/divergence-watchdog.yml`)
- I-21: One git worktree per session via `scripts/dev/new-session.sh` → `session/<name>`; `guard_main_worktree.py` refuses checkout/switch in the primary tree. OverSteward links the kit from `shared/`; other repos carry copies, currently drifted (L-DEV-1) (`shared/scripts/dev/new-session.sh:44`, `tests/test_deployed_links.py`)
- I-23: An open `ci-red` issue stops the line on its repo: dispatch refuses every issue but that `ci-red` issue and one declaring `Closes #<m>` for it, and an open `dispatch-paused` issue refuses everything. A dispatch past `ci-red` needs `--override`, recorded as a comment on each open `ci-red` issue. The promote guard refuses opening or merging a GS or AG staging→main promote while one is open (a merge is a promote when GitHub reports base `main` and a head carrying staging, and one it cannot read is refused), though not the later merge `gh pr merge --auto` leaves to GitHub; it is registered in OverSteward, and in GS and AG on `staging`; sessions in a GS or AG primary checkout on `main` lack it until the next promote. GS files `ci-red` issues for PRs into `staging`, AG for PRs into `staging` and `main` (`src/oversteward/intake/line.py` (`stop_line`), `scripts/intake.py line`; `scripts/ci_red.py` (the `ci-red` sweep); `shared/skills/dispatch/SKILL.md` §2, `playbook.md` step 8; `shared/scripts/dev/guard_promote_ci_red.py`, deployed as `.claude/hooks/guard_promote_ci_red.py`)
- I-25: AG staging runs on its own tenant database, `aigranthelper_staging`: `config/settings/staging.py` refuses to boot when the default alias names any other, and the staging-only writers (`seed_staging`, `import_public_content`) refuse unless the server reports that name. Staging still shares B2, Typesense, Cloudflare, Resend and Sentry with production. On AG `staging`; `main` gets it at the next promote (AG `origin/staging` (c92e4f5e1, 2026-12-17) `config/settings/staging.py`, `config/settings/staging_guard.py` (`STAGING_DATABASE_NAME`), `apps/core/database_identity.py`, `apps/ops/staging_seed.py`, `apps/ops/public_content.py` (aigranthelper#3372, #3405); the shared services from OS#884's scope, unverified against Railway)

## Liabilities

- G1 (aigranthelper; `scripts/tools/check_research_drift.py`; data contract §8.3): The drift check covers the `_generated.py` mirror, not `_views.py`, which is AG's real read surface. The check also exits 0 when the GS schema snapshot 404s
- G5 (aigranthelper; AG#3429 (capture and grading); GS#4488 (v1 kept callable until the figures are recorded)): User signals (UserFunderSignal saved/dismissed, match feedback, match interactions) live in AG tables and are not yet graded. Decided (Nathan 2026-12-17, seam A) that AG grades them into labels and evaluates each match function itself, and only aggregate figures reach GS; no tenant row leaves AG
- L-AG-2 (aigranthelper; `apps/ops/management/commands/backup_database.py`, `docs/CROSS_REPO_SCHEMA.md`): AG's primary-checkout `.env` was found 2026-08-05 to hold a `DATABASE_URL` for a deleted Neon project. **Unverified since**: the credential hook rightly blocks probing it. AG's `backup_database` ABOUTME and `docs/CROSS_REPO_SCHEMA.md` still describe a Neon tenant DB
- L-AG-3 (aigranthelper; AG#2473 (open), under OS#750): The test settings have no database host guard
- L-AG-4 (aigranthelper; `git grep -l "def _sentry_check_in_start" origin/main -- apps/` (AG f2a8d99); OS#640 comment (SMELL-002 ratchet)): The `_sentry_check_in_start/_finish` pair is copied into 13 management commands across accounts, billing, ops, reporting, research, seo and studio (AG b160e9e); with docstrings and comments stripped, the 11 copies read at f2a8d99 fell into three variants. The shared helper `apps/core/cron_checkin.py` exists, and only `monitor_crawl` calls it
- L-AG-5 (aigranthelper; `git grep -n "def _apply_[a-z_]*cache_control" origin/main -- apps/` (AG f2a8d99)): `city_views.py`, `sector_views.py` and `seo/lead_views.py` each copy the anon-public / authed-no-store branch that `research/views.py`'s `_apply_detail_cache_control` reaches through `_apply_read_cache_control`, instead of calling one shared helper
- L-AG-6 (aigranthelper; AG#3027 (open), under OS#750): No entitlement census, and no report-only reconciler against the payment processor's ledger
- L-AG-7 (aigranthelper; AG#3028 (open), under OS#750): No database restore drill; a restore of AG's database is assumed, not proven
- L-AG-8 (aigranthelper; AG#3029 (open), under OS#750): No webhook outcome ledger, and no replay
- L-AG-9 (aigranthelper; AG#3030 (open), under OS#750): No load scenarios on the local bench; capacity under a surge is unmeasured
- L-AG-10 (aigranthelper; AG#3031 (open), under OS#750): No capacity fix chosen yet; it waits on the load measurements and on Nathan's OK for one run in the isolated load-test environment
- L-AG-11 (aigranthelper; AG#3032 (open), under OS#750): No tenancy sweep test
- L-AG-12 (aigranthelper; AG#3033 (open), under OS#750): Not yet one writer for the plan field, with a log
- L-AG-13 (aigranthelper; AG#3034 (open), under OS#750): No staging checkout test
- L-AG-14 (aigranthelper; AG#3035 (open), under OS#750): No semgrep scan in the lite gate
- L-AG-15 (aigranthelper; AG#3036 (open), under OS#750): No latency signal and no readiness check
- L-AG-16 (aigranthelper; AG#3037 (open, needs-input), under OS#750): Four data-model questions under the resilience epic wait on Nathan's answer
- L-AA-1 (ai-assistants; `src/almoner/wp/api.py` (363 lines), `src/almoner/wp/ftp.py`): ai-assistants keeps its own WP REST client and FTP module beside the wphelper dependency (I-9)
- L-DEV-1 (oversteward; `/sync-status`; OS#572): Dev-family copies drift: `new-session.sh` is one version behind in every repo; exchequer's `guard_main_worktree.py` differs; `worktree_doctor.py` is absent in wphelper, ai-assistants, exchequer, gaudi and pre-#571 in AG, GS, fiscus
- L-FI-1 (fiscus; Fiscus `src/fiscus/andon.py:20-27`, `subjects/*/contract.yaml`): Fiscus andon aggregation is a Phase-0 stub, and the AG/dispatch subject contracts are `status: stub`; exchequer and gaudi lack the andon template
