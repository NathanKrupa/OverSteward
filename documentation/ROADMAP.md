ABOUTME: OverSteward roadmap — what's been done, what's in flight, what's next, what's shelved.
ABOUTME: Pulls from registry.yaml, OVERSTEWARD.md horizons, TODO_BACKLOG, open issues, script stubs, and recent architectural moves.

# OverSteward Roadmap

**As of 2026-08-10** (second dream-produced reconciliation, OS#231's intent pass). Authoritative for "what we're trying to do, what's been done, and what's next." Pull-based — refresh whenever a horizon item lands or a new one promotes from backlog. **Read §3.8 then §3.7 then §3.6 then §3.5 first** for current state — the June–July 2026 program lives there; §2–§4 cover through early May and some of their "next up" items have since shipped (corrections in §3.5/§3.6). Maintenance of this file is becoming a dream-cycle responsibility (§13.4 intent pass, OS#231); `/refresh-docs` sweeps it monthly as the backstop.

Source files this roadmap consolidates:
- `OVERSTEWARD.md` (vision, two pillars, phase plan)
- Open issues (Horizon 1) + `TODO_BACKLOG.md` (Horizons 2-3)
- `git log -p -- estate-map.yaml` (recent architectural moves)
- Open Oversteward issues (`gh issue list`)
- Script stubs (`scripts/{coordinator,gather,diff,sow,sweep}.py`)
- `IDEA_STORE.md` (parking lot — not a commitment)

---

## §1 What this project is

OverSteward is a **two-pillar steward** for the House of Krupa Claude Code estate:

1. **Governance (sync).** Keep the `CLAUDE.md`, soul, persona, and shared-skill state of all 14 managed contexts aligned with the canonical `shared/` source. Today: manual sync. Goal: scripted with safety gates.
2. **Orchestration (dispatch + visibility).** Send scoped agents to work GitHub-issue queues across the five pickup repos (aigranthelper, grantspider, wphelper, ai-assistants, fiscus). Provide the inbox / status surface so Nathan never becomes the queue bottleneck.

Both pillars share the same posture: **propose, don't impose**. Nathan is the principal; OverSteward is the gentleman's gentleman.

**Strategic frame.** OverSteward is the supporting infrastructure for a broader workflow-as-IP thesis: the model is the chip, the workflow is the firmware, the product is the appliance. Customer-facing IP lives in Grant Helper Pro (Sphere I, with Matchmaker as the design lead). OverSteward owns Sphere II (Internal/DevOps — pickup playbook, drift checks, ontology surface, governance sync) and provides the cross-repo plumbing that Sphere I depends on. Full strategic blueprint in [DETERMINISTIC_AGENTS.md](DETERMINISTIC_AGENTS.md).

**Sibling project landed.** [Fiscus](file:///c:/Users/natha/OneDrive/Tech/Python/Fiscus/) (Latin: *imperial treasury* — "our learning is our treasure") was scaffolded 2026-05-14 as the dedicated observation-and-kaizen platform — separate repo, peer to OverSteward and aigranthelper, multi-subject scope, six subjects registered (ghp-matchmaker, ghp-general, dispatch, grantspider-crawler, research-drift, fiscus-meta). All five open questions from [captures/kaizen-architecture.md](captures/kaizen-architecture.md) §9 resolved. Two AG issues filed for the producer side ([aigranthelper#514](https://github.com/NathanKrupa/aigranthelper/issues/514) feedback button, [aigranthelper#515](https://github.com/NathanKrupa/aigranthelper/issues/515) general telemetry endpoint). Now registered in `registry.yaml` and `estate-map.yaml` (`repos:`).

---

## §2 Done — Phase 1 (Governance foundation)

Complete since 2026-02-26. Its session log lived in `Stewards_Ledger.md`, retired 2026-10-21 (OS#614) and kept in git history.

- All 14 contexts registered in `registry.yaml` (5 local VS Code + 2 Obsidian + 7 GitHub-only).
- Canonical souls deployed: `chestertron.md`, `macgregor.md`. MacGregor soul-protected — never leaks.
- Canonical personas deployed: `angelico.md` (Creative Director), `herald.md` (Marketing Counselor).
- `~/.claude/shared/` deployed working copy populated and stable.
- `@file` import composition working in Home_Obsidian, GH_Obsidian, all VS Code repos.
- `[oversteward:managed]` / `[oversteward:local]` ownership markers in all migrated `CLAUDE.md` files.
- First manual sync check ran 2026-02-26 → `reports/2026-02-26.md`. All 6 local contexts pass.
- Skill distribution wired: `shared/skills/create-todoist-task.md` → 9 contexts.
- `billions` David-soul exception captured as `soul_in_local: true` registry field.
- Registry schema v2 pinned in `documentation/registry-schema.md`.

---

## §3 Done — Phase 2 (Orchestration shipping)

Heavy delivery between 2026-04-15 and 2026-05-07. Center of gravity moved here.

### Dispatch surface (now in mid-life)

- `/dispatch <repo> <n>` — scoped subagent worker (PRs #4, #5, #9–#19, #23–#27).
- Four repo-scoped subagents in `shared/agents/`: `aigranthelper-dev`, `grantspider-dev`, `wphelper-dev`, `ai-assistants-dev`.
- Universal playbook v1.9 (`.claude/skills/dispatch/playbook.md`) — 19 steps, worktree isolation, structured YAML final report, harness-dropped detection, baseline-snapshot pattern, full-suite test gate.
- Self-critique gate (PR #4) — pre-PR coherence audit against past failure modes.
- `dispatch-paused` kill-switch (PR #15) — repo-level abort if a paused issue is open.
- Worktree non-negotiables hardened (PRs #18, #19, #24, #25) after grantspider #426 / #538 / #543 postmortems.
- **In-session pickup the default since 2026-05-06.** `/dispatch` retired in the former `architecture.md` §5 (deleted by OS#640; `git log -p -- architecture.md`); workflow content survives as `documentation/issue-to-pr-workflow.md` and `documentation/repos/*.md`. Driven by Anthropic Claude Code harness silent-termination bug (#47931 / #47936) and the April 2026 metered-Managed-Agents launch — in-session work on the existing Max subscription is the cheapest reliable path. The skill files are still on disk pending a deliberate retirement PR.

### Visibility surface

- `/project-status` — Python-backed (`scripts/project_status.py`), four-repo parallel fetch, ~2-3s runtime. 30-day metrics + stale `needs-input` counter (PR #13). Scoping surface folded in (PR #10) — surfaces oldest unscoped issue per repo when ready queue thins.
- `/questions` — ad-hoc list of `needs-input` issues across all dispatch targets, flags >=48h items.
- `/answer <repo> <n>` — GH-native per-issue reply (PR #16). Replaced retired Inbox round-trip (`/morning-digest` + `/answer-flow` removed H1-5).
- `data/pipeline_history.jsonl` — daily snapshot row per repo.
- `data/tool_registry.md` — generated catalogue for "what tools live where" (universal pattern across pickup repos; `scripts/tools/generate_tool_registry.py`).

### Cross-repo data contracts (oversteward-owned governance artifacts)

- `documentation/data-contract-grantspider-aigranthelper.md` v1.2 (PRs #17, #20, #28, #30) — producer/consumer surface, snapshot/cache distinction, dual-write rules.
- `estate-map.yaml` (OS#640; succeeds the PRs #21, #22, #31, #35 snapshot) — the estate capability map: repos, capabilities, seams, invariants, known liabilities. Scope/plan-time read.

---

## §3.5 June 2026 — Sphere II expansion (reconciled by the first dream cycle, 2026-06-24)

> §2–§3 cover through early May. The center of gravity since has been a wave of
> Sphere-II (internal/DevOps) capability. This section is the intent-reconciliation
> pass's output: intent → built → in-flight, plus the started-not-landed gap.

### Shipped (June)

- **The Telegraph** — one Telegram chat (`@KrannocBot`) as Nathan's single front
  door to every repo, ending copy-paste-between-windows. Operator skill
  (`/telegraph-operator`), cross-repo issue relay, two-mode trust (ambient
  needs-scoping vs conducted per-plan). Validated 2026-06-18 running a full
  multi-repo dev day from his phone. **Deaf-detector watchdog (PR#116) merged
  2026-06-24.** Nathan's favorite invention.
- **Sleep-time consolidation (the dream cycle)** — cold-path session→memory +
  nightly reconciliation. Design PR#94; engine components a–d merged
  (#106/#108/#110/#112/#113); `steward-memory` private repo is the git-tracked
  memory source-of-truth, deployed to `~/.claude` by `scripts/deploy_memory.py`.
  **First full cycle ran 2026-06-24 — this refresh is its output.**
- **OverSteward became a dispatch target** (#100) with an `oversteward-dev` agent
  (pytest + gaudi gates, no CI/ruff). Now appears in `/project-status` + `/questions`.
- **exchequer** — private back-office counting-house (cost/MRR ingestion via
  `exchequer pull`, CSV ledgers, monthly close; zero LLM tokens at runtime).
  Created 2026-06-08; GA4 + Anthropic/Stripe/Neon/Railway seams.
- **The Vintner** — runtime pipeline-health monitor for Grant Helper Pro; design
  approved PR#71, read-only Neon roles live on both projects; Phase-1 spine in build.
- **WSL2 port** — all 7 repos migrated to WSL2; uv adopted in Fiscus/Gaudi/
  OverSteward; OneDrive copies dormant. WSL-resilience process added after the
  2026-06-17 update-wipe (integrity gate + safe-update-with-rollback + backups).
- **Estate-wide git hygiene** — merge-commit-only locked on all 6 code repos
  (2026-06-19; squash+rebase off); session-per-worktree discipline (guard hook +
  `new-session.sh`); `sync_repos.py` (#92) keeps dev checkouts current; GS
  master→main rename with `main ⊆ staging` invariant.

### Started, not yet landed (the gap to watch)

| Item | Where | State |
|---|---|---|
| Telegraph Epic Conductor (Phase 3) | OverSteward | scoped, supervised multi-repo epic execution; not built |
| Dream-cycle trigger (component e) | OS#114 | engine exists; nothing fires it automatically — today's cycle was hand-run |
| The Vintner Phase-1 spine | OverSteward | design approved (PR#71), implementation in progress |
| GS Tuesday-night enrichment trigger | GS#1526 | in-session trigger filed 2026-06-24 |
| GS enrich-drain counter bug | GS#1525 | `totalApplied` undercount filed 2026-06-24 |
| Memory SoT write-back | steward-memory | hot-path writes land only in deployed `~/.claude`; the dream cycle reconciles each run (did 2026-06-24), but there is no automatic between-cycle write-back |

### Stale-but-now-true corrections to §2–§9 below

- §5 listed `/sync-status` and `scripts/gather.py` as "next up" — **both shipped.**
- §1's "five pickup repos" is now **six** (oversteward added as a control-plane
  pickup target, #100) plus **exchequer** as a seventh dispatch target.
- §7's "Phase 2 governance scripts stubbed" liability has partially cleared
  (gather + sync-status exist; diff/sow still pending).

---

## §3.6 July 2026 — hardening + the dream grows hands (reconciled 2026-07-26)

> Second reconciliation pass, hand-run. The June §3.5 wave built Sphere-II
> capability; July's center of gravity was **hardening** (security, credential
> hygiene, budget discipline) and **completing the dream cycle's Phase 1**.
> The trigger for this pass: Nathan caught the roadmap a month stale — the
> §13 reconciliation passes were designed but never built (epic OS#230 now
> tracks building them; OS#231 intent/roadmap pass, OS#232 ought-vs-actual).

### Shipped (late June–July)

- **Happy adopted as the phone connection; Telegram removed entirely**
  (Nathan-law 2026-07-02, reversing the pilot-don't-replace verdict). Transport
  + machinery out (#180), `telegraph-operator` slimmed to a transport-agnostic
  skill (#184). The Telegraph *membrane* survives; the bot does not. Open:
  OS#193 (self-host the relay — moot since Happy was retired for Claude Code
  Remote Control, 2026-11-30).
- **Dream cycle Phase 1 complete and running.** Trigger component (e) shipped
  (OS#114 closed: sign-off primary + Stop-hook + cron backstop). Split-brain
  memory store reconciled onto git-backed `steward-memory` with the harness
  path symlinked in (OS#195) — this also closes §3.5's "memory SoT write-back"
  gap row. Standing-Orders memory architecture per Nathan-law: dream-generated
  two-axis tiers + strict classifier (OS#203), laws gate (OS#206), graveyard
  gate (OS#208), durable FlaggedStore open set (OS#134). Cycles run routinely
  (last: 2026-07-25).
- **Security wave — estate red-team process** (epic OS#219): Tier-1 secret-scan
  gate (gitleaks) wired estate-wide with `/sync-status` drift check (OS#221);
  linked-worktree scans fail closed (#225-fix); estate **secrets registry** +
  new-secret process (`documentation/secrets-registry.md`, OS#224); custom
  gitleaks rules (WP app-passwords); Cloudflare API/purge tokens registered.
  Guard-hook family: read-only Neon deny-by-default (#196), destructive-command
  guard (#176), hook-evasion hard-deny + untrusted-issue boundary (#173).
  Open: red-team Phase 0.5 excavation (OS#220), Phase 2 `/red-team` harness
  (OS#222), estate-wide hook registration (OS#192, OS#182).
- **The Vintner is live** — Phase-1 spine shipped: read-only `vintner_reader`
  role, `corpus_funnel_v` view, `/pipeline-status` skill (counts, coverage,
  velocity, AG-visible gap). Post-ship fixes: schema-drift verdict (#215 PR),
  stage-10 freshness keying (#216). Open: alerting layer (OS#229), batch-cadence
  freshness mis-flags (OS#218).
- **CLI connection standard** (OS#200) — GA4/GSC/Railway/Sentry/Neon connect
  via CLIs, not MCP servers (transport churn); canonical reference in
  `shared/references/cli-connection-standard.md`.
- **Dispatch surface now seven targets** — exchequer (private counting-house,
  created 2026-06-08) and OverSteward itself both dispatchable; registry list:
  aigranthelper, grantspider, wphelper, ai-assistants, fiscus, exchequer (+
  oversteward-dev for this repo).
- **Sphere I context (GS/AG, for the gap table):** GS Part XV backfill complete
  (~89k accepts-unsolicited signals); `funding_profile` mass-run producer merged
  (GS#1936/#1938), run paused at ~72.7k of ~136k by the **Neon budget freeze**
  (serve-only through 2026-07-31; resume + Dagster un-pause 2026-08-01). AG SEO
  epic (AG#1254) Phase 0 staged; edge-cache rollout (AG#1255) queued behind the
  enrichment full run per Nathan's no-cache-fill ruling.

### Corrections to §3.5's gap table

| §3.5 row | Now |
|---|---|
| Dream-cycle trigger (component e) | **shipped** — OS#114 closed |
| The Vintner Phase-1 spine | **shipped** — `/pipeline-status` live; alerting is the open half (OS#229) |
| Memory SoT write-back | **resolved** — OS#195 symlink cutover; one physical store |
| Telegraph Epic Conductor (Phase 3) | **parked** — Telegram removal and the move to a phone relay (now Remote Control) changed the substrate; re-scope only on demand |
| GS #1525 / #1526 | not re-verified in this pass — check on next sweep |

### Started, not yet landed (July watch-list)

| Item | Where | State |
|---|---|---|
| Dream Phase 2 — reconciliation passes | OS#230 (epic), OS#231, OS#232 | intent/roadmap pass in build 2026-07-26; ought-vs-actual queued |
| Red-team Phase 0.5 + Phase 2 | OS#220, OS#222 | filed, undispatched |
| Estate-wide guard-hook deploy | OS#192, OS#182 | hooks live in OverSteward only |
| Vintner alerting layer | OS#229 | report spine exists, alerter unbuilt |
| Happy relay self-host | OS#193 | moot — Happy retired 2026-11-30; Remote Control is the transport |
| Neon unfreeze ritual | memory (2026-08-01) | resume mass-run + re-enable Dagster + merge GS#1941 |

---

## §3.7 Late July–August 2026 — the dream reconciles itself (reconciled 2026-08-02)

> First reconciliation produced BY the dream cycle rather than by hand — OS#231's
> intent pass, built in the previous wave, running on its own output. The period's
> center of gravity was **the byte-copy family growing teeth**: `/sync-status`
> learned to audit the whole canonical `shared/scripts/dev/` set against each
> repo's origin ref, and the format gates closed the residue gap that had been
> failing CI on merges nobody had touched.

### Shipped (2026-07-28 → 08-02)

- **The canonical-family audit is real** (#242 → PR #257, #241 decision recorded).
  `/sync-status` now reports every member of `shared/scripts/dev/` per repo as
  present-identical / drifted / absent / absent-but-doctrine-referenced, compared
  against each repo's **origin default branch** rather than the stale local
  checkouts — which is what let real drift slip past the old check. The
  formatter-exclusion decision (#241) is recorded in the byte-copy treaty so
  Python members can finally be byte-identical across repos with differing ruff
  line-lengths. Skill doc followed in PR #258.
- **Format gates: the formatted bytes are now the committed bytes** (#78 → PR
  #259). `format_staged.py` + `require_formatted_commit.py` joined the canonical
  family, so `verify` can no longer certify unformatted bytes — the exact
  residue that had been red-lighting CI on unrelated merges.
- **The worktree wrong-source trap is guarded and deployed** (#249 → PR #254,
  #240, #255 → PR #260). `new-session.sh` prints the *worktree's* PYTHONPATH
  rather than the primary checkout's (a `$PWD` expansion-timing bug with two
  consumers wanting opposite behaviour), `check_worktree_imports.py` is canonical
  and now byte-deployed into OverSteward itself, and `.envrc`/`.venv` are
  gitignored so session trees stop carrying strays.
- **Dream step 5 unblocked** (#250 → PR #256). The roadmap probe expanded to an
  invalid `cycle roadmap` command; it is a top-level `roadmap` subcommand. This
  section exists because that one-word fix landed.
- **The AG+GS audit capture is on master** (#243) — the four-Fable-auditor
  path-to-1000-customers audit, previously stranded in an unmerged worktree.
- **Dispatch heartbeat push reinstated** (#239) — foreground agents are not
  crash-safe, so the heartbeat commit is insurance the foreground move had
  wrongly retired.

### Corrections to the §3.6 watch-list

| §3.6 row | Correction as of 2026-08-02 |
|---|---|
| Dream Phase 2 — reconciliation passes | **Intent/roadmap pass LANDED and self-hosting** (OS#231 closed; this §3.7 is its first output). Ought-vs-actual (OS#232) still queued. |
| Neon unfreeze ritual | Superseded by the GS#1989 triage: eight of nine failing prod jobs fail **100%** of runs, so the fleet needs repair before any unfreeze reasoning applies (GS#2004–#2009). |

### Started, not yet landed (August watch-list)

| Item | Where | State |
|---|---|---|
| Canonical family drifts *upward* from its own home | OS#261 | canonical test members are strict subsets of OverSteward's own copies — every other repo runs the weaker suite |
| Commit-time gates not actually installed | OS#244, #246, #247 | `core.hooksPath` points at a nonexistent `.githooks`, so `.pre-commit-config.yaml` never runs; three PRs open since 07-29 |
| Routines + `/goal` harness adoption | OS#252, OS#253 | filed; #252 gated on the Max-vs-metered billing question |
| Guard hook vs env-mutating uv in a shared-venv worktree | OS#248 | needs-scoping |
| `/corrections` operator skill | OS#251 | the living-channel keystone (AG#1351) landed; the operator triage skill has not |
| Estate-wide guard-hook deploy | OS#192 | still OverSteward-only — carried unchanged from §3.6 |

> **Unfiled intent spotted in transcripts** (flagged, not filed, per OS#230
> decision 2): the B2 backup **drill** failed its first monthly slot, so the
> restore path is unverified estate-wide — the highest-consequence untracked item
> seen this period.

---

## §3.8 August 2026 — the estate starts opening its own defects (reconciled 2026-08-10)

> Second dream-produced pass. The period's center of gravity was **turning the
> session's opening minutes into a drain**: two deterministic session-start
> sweeps now run before the day's work — `/kaizen` (one recurring process defect,
> OS#332) and `/sentry-triage` (one production-error queue, OS#338). Both were
> built on the same shape, deliberately: a pass and not a gate, Nathan's assigned
> work first, a recorded verdict or the queue never drains, and an exit code that
> distinguishes "I found nothing" from "I could not look."
>
> The forcing evidence: the 2026-08-08 trajectory analysis found **nine error
> classes recurring across 9–11 distinct PRs each**, every one already written
> down in a note that nothing read. The lesson loop was severed at the read end,
> not the write end.

### Shipped (2026-08-03 → 08-10)

- **The kaizen session-start pass is live** (OS#332 → PR #333, #335). Ranks
  recurring-lesson clusters by measured recurrence out of Fiscus, plus
  `kaizen`-labelled issues; `kaizen resolve` records the verdict that retires an
  item (`promoted`/`declined`) or keeps it queued (`deferred`). `kaizen next`
  exits **2** on an empty pattern report over a large corpus — a broken
  instrument, never a quiet backlog. Wired into CLAUDE.md as the first act of
  every session.
- **The Sentry queue is a swept queue** (OS#338 → PR #340; OS#339 → PR #342).
  Deterministic zero-LLM sweep + `/sentry-triage` skill + session-start wiring;
  steady state is inbox zero on *issues*, not zero events, with every issue
  fixed, filed, or resolved-with-reason. A weekly systemd backstop runs the sweep
  headless. The 2026-08-10 queue was canonicalized into `MASTER_TODO.md` (PR
  #337) and the GS Sentry DSN recorded in the secrets registry, replacing a
  folklore line (PR #336).
- **The trajectory-promotion pass closes the lesson loop** (OS#325 → PR #331).
  Monthly dream pass that promotes recurring trajectory lessons into doctrine —
  the write-end complement to kaizen's read end. With the intent/roadmap pass
  (OS#231) this is the second of Phase 2's reconciliation passes to land; only
  ought-vs-actual (OS#232) remains.
- **The dream cycle became operable unattended** — `dream-cycle.service` names
  the Claude CLI by absolute path (OS#341 → PR #343), after the systemd `--user`
  PATH swallowed the bare `claude` invocation exactly as it had for the retired
  Telegraph supervisor unit (OS#119). The durable `flagged.jsonl` open set was
  migrated to the current schema in place this cycle; the round-trip defect that
  drops holds is still open (OS#334).
- **The worktree-discipline family reached its hardened form.** Per-worktree test
  databases (OS#276 → PR #277); teardown that destroys **last** and finds *every*
  database a worktree owns (OS#283, #286 → PR #290); refusal when the derivation
  is missing rather than a silent green (OS#305 → PR #311); never deleting a
  *tracked* `.envrc` (OS#308 → PR #310); and an orphan `sweep` that reconciles
  container databases against live worktrees (OS#296 → PR #301) after seven
  unnameable databases accumulated in one grantspider evening.
- **The guard hooks stopped being fooled by shell syntax.** `guard_shared_venv`
  now matches uv verbs by lexing rather than raw text (OS#267 → PR #271), refuses
  bare `uv run` because the implicit sync *is* the capture path (OS#294 → PR
  #295), and treats a backtick as a command position (OS#298 → PR #303); both
  regex guards — including the class-1 hard deny — are anchored at command
  substitutions (OS#302 → PR #306), and `_DB_CLIENT` sees a client inside one
  (OS#307 → PR #312).
- **Commit-time gates are installed, not merely configured** (OS#244, #246). The
  gaudi gate was scoped, installed and cleared, and the CI watchdog sits behind
  the commit-time gate — closing §3.7's "`core.hooksPath` points at a nonexistent
  `.githooks`" row.
- **Agent cards were re-verified against origin, and taught to stop asserting
  what rots** (OS#309 → PR #314, plus #300, #315, #316) — pip-in-a-uv-repo, a
  wrong Postgres major, an omitted docs-only CI passthrough, and AG's app DB
  misrecorded as Neon rather than Railway Postgres.
- **The docs-author agent shipped** (PR #319, #320, #321) — a client-facing
  help-centre author writing drafts only, with documentation reframed as a **UX
  triage instrument**: what is hard to document is usually hard to use.
- **Sphere I context (GS/AG, for the gap table):** the GS website-contamination
  arc closed end-to-end — diagnosis (GS#2160), resolver gates in the enrich drain
  (GS#2169), and cleanup applied to production (GS#2164, #2171, #2178), repairing
  **5,708 websites, 2.72M links, and 15,940 chunks**. The Haiku website verifier
  (GS#2172, #2173) was built, promoted, and is running. AG's documentation run
  wave 1 closed eight issues (AG#1472, #1480, #1490, #1506, #1512, #1516, #1517,
  #1527).

### Corrections to the §3.7 watch-list

| §3.7 row | Correction as of 2026-08-10 |
|---|---|
| Commit-time gates not actually installed (OS#244, #246, #247) | **resolved** — #244 and #246 merged; #247 closed, superseded by the guard-hook work |
| Guard hook vs env-mutating uv in a shared-venv worktree (OS#248) | **shipped** — PR #264, then hardened four times (OS#267, #294, #298, #302) |
| Canonical family drifts *upward* from its own home (OS#261) | unchanged — still open; canonical test members remain strict subsets of OverSteward's own copies |
| Routines + `/goal` harness adoption (OS#252, #253) | unchanged — filed, undispatched |
| `/corrections` operator skill (OS#251) | unchanged |
| Estate-wide guard-hook deploy (OS#192) | now measured — OS#304 names the specifics (GS lacks `guard_shared_venv`, AG wires no hooks at all); still OverSteward-only |
| **Unfiled B2 restore-drill flag** | **filed and closed** — GS#2009 covered `backup_drill` among four failing prod jobs (closed 2026-08-04). Residual: a per-DB backup failure still fails green (GS#2122, open) |

### Started, not yet landed (August 10 watch-list)

| Item | Where | State |
|---|---|---|
| Dream Phase 2 — ought-vs-actual pass | OS#232 (epic OS#230) | the last unbuilt reconciliation pass; intent/roadmap and trajectory-promotion both live |
| Dream flagged-set integrity | OS#334 | schema migrated in place this cycle; the migration round-trip still drops holds |
| Memory retrieval | OS#324 | capture works, retrieval does not — two facts were in the store and neither reached the session that needed them |
| Trajectory tagging | OS#329 | 52% of lessons untagged — this is the *input quality* of the kaizen queue |
| "A check that reports success must prove it can fail" | OS#327 | the canary law, generalized from kaizen's and sentry-triage's exit-2 rule; doctrine not yet written |
| Agent-card rot | OS#328, OS#270 | cards corrected this wave; the mechanism that rots them is untouched |
| Guard family estate-wide | OS#304, #192, #182, #272 | still OverSteward-only; OS#272 also carries the raw-text false-positive sweep |
| Credential-hygiene hook gap | OS#323 | `railway variables --kv` slipped a private key through a filtered pipeline |
| Estate-wide uv transition | OS#318 | GS CI is still 27 pip installs and a pip-era lock |
| GS worktree doctor unreachable | OS#322 | the checkout that owns the worktrees cannot reach the doctor |
| Tool-registry drift guard | OS#274 | generator discovery still rglob, not `git ls-files` |
| Red-team Phase 0.5 + Phase 2 | OS#220, OS#222 | carried unchanged from §3.6 |
| Vintner alerting layer | OS#229 | carried unchanged — report spine exists, alerter unbuilt |
| Happy relay self-host | OS#193 | moot — Happy retired 2026-11-30; Remote Control is the transport |

---

## §3.9 Mid-August 2026 — telling "down" from "quiet" (reconciled 2026-08-17)

> Third dream-produced pass. The week's through-line was **closing the gap
> between a clean report and a healthy estate**: Sentry inbox zero coexisted for
> two days with a CRASHED embedding service (no error event, no finding), a
> silently dead CI watchdog let a poisoned-index commit gut `master`, and a
> valid fast-forward pull rewrote the wrong trunk three times in one evening.
> Each got the same treatment as kaizen/sentry before it — a deterministic
> instrument whose exit codes distinguish "I measured nothing wrong" from "I
> could not look."

### Shipped (2026-08-11 → 08-17)

- **The liveness sweep is the third session-start pass** (OS#353 → PR #354).
  `service_liveness.py` reads every `registry.yaml` context carrying a
  `railway:` block and reports services that are down or unclassifiable —
  because a crashed Railway service emits **no Sentry issue at all**, and
  GrantSpider's `embedding` sat CRASHED for two days behind a clean triage
  sweep. A clean result names the count it checked ("all 20 accounted for");
  a project that cannot be read fails the whole sweep.
- **Trunk discipline became mechanical** (PR #346, #347, #348). `git pull
  <remote> <ref>` merges into whatever branch is *checked out* — a valid
  fast-forward, exit 0, no warning — which moved grantspider's `main` onto a
  staging commit three times in one evening. Now: `guard_trunk_pull.py`
  refuses the dangerous shape on a protected branch (defence in depth);
  `sync_repos.py` reads `primary_branch` from registry.yaml, repairs a
  stranded trunk when provably lossless (`git rev-list <branch> --not
  --remotes`), and runs nightly; and the doctrine "the primary checkout tracks
  what production runs — not the repo's default branch" is written down with
  the AG/GS table. Rollout to the remaining repos is OS#350.
- **The master tree was gutted and restored** (PR #366; OS#365 closed). PR
  #361's poisoned-index commit shipped a silent mass deletion of the tracked
  tree, and the CI watchdog that should have caught it was itself dead —
  GitHub Actions had silently stopped consuming events, so PR #361 got no CI
  run despite healthy triggers. The tree was restored and the
  read-git-status-unfiltered / compare-changedFiles-to-intent habit entered
  memory. The GIT_* scrub that PR #361 carried (hook-exported `GIT_DIR`
  hijacking `git -C`) survived the restore; its test residue is OS#363.
- **Inert controls entered doctrine** (PR #351, then PR #368). A guard the
  passing state shares with the forgotten state is not a control: fail closed
  and force a recorded decision in the same diff (grantspider#2101), and a
  prohibition is inert while the same document still prescribes the forbidden
  form (OS#297). The kaizen pass then promoted its 5×-recurrence cousin:
  a canonical byte-copy family's formatter exclusion lands **in the same diff
  as the family's first deploy**, never as a follow-up.
- **The byte-copy family audit got honest about its own blind spots** (OS#357
  → PR #359; OS#355 → PR #356). Fiscus is now tracked in the family (two venv
  captures had gone undetected because the doctor was never deployed there),
  a dead `local_path` reports as drift rather than silently vanishing from
  the audit, and the credential-hygiene hook allow-lists the loopback
  test-bench URL shapes it had blocked five measured times in GS.
- **Sphere I context (GS/AG, for the gap table):** the fiscal-synopsis arc
  promoted to GS `main` and its prod migration applied under the delegated
  arm; the promote→apply gap crashed the daemon-watchdog and the fix shipped
  same-day (GS PR#2263 — `tolerate_behind` for the watchdog entrypoint only;
  DB-ahead stays a hard refusal everywhere). The NTEE backfill closed **by
  vacuity** — the joinable cohort was already drained, and the remaining
  1.33M uncoded grants are structurally uncodable or absent from a BMF
  snapshot that may be filtered (GS#2256). AG's pin-bump bot was caught
  regenerating the model mirror under pip against a uv.lock world (AG#1579
  ruling: regenerate under the lock; Django 6.1 held for Nathan), and the
  Grant Studio ↔ Applications bridge was filed (AG#1583). The locked
  fiscal-synopsis sample PDF is committed as the format reference (PR #367).

### Corrections to the §3.8 watch-list

| §3.8 row | Correction as of 2026-08-17 |
|---|---|
| Dream flagged-set integrity (OS#334) | still open, and now measured twice — OS#345 adds that finalize crashes outright on pre-refactor holds |
| Guard family estate-wide (OS#304, #192, #182, #272) | one new member (`guard_trunk_pull`, PR #347) born OverSteward-only like the rest; rollout is OS#350 |
| Tool-registry drift guard (OS#274) | widened into OS#358 — 4 registries months stale, the generator family drifted to 5 distinct hashes, no automated cadence |
| Agent-card rot mechanism (OS#328, #270) | unchanged, and OS#360 adds a rotted doctrine row (the branch table said AG's default is `main`; it is `staging`) |
| Kaizen input quality (OS#329, #352) | unchanged — and OS#352's degraded-detector confidence gap remains open against the exit-2 law |
| All other rows | carried unchanged (OS#232, #324, #327, #323, #318, #322, #220/#222, #229, #193) |

### Started, not yet landed (August 17 watch-list)

| Item | Where | State |
|---|---|---|
| Dispatch subagents hang on settings.json writes | OS#364 | hook-registration work must become operator-only |
| GIT_DIR-exported test failures | OS#363 | 18 OverSteward-local tests fail; no gate exercises the class |
| Canonical test_worktree_guard gaudi debt | OS#362 | +5 findings over fiscus's copy — clean at source, then converge |
| Branch-table doctrine rot | OS#360 | AG default branch is `staging`, docs say `main` |
| Tool-registry regeneration estate-wide | OS#358 | subsumes OS#274 context: stale registries + drifted generators + no cadence |
| guard_trunk_pull rollout | OS#350 | OverSteward-only, like every guard at birth |
| Checkout sweep wedged by untracked file | OS#349 | permanent wedge, no override path |
| Dream flagged-set integrity | OS#334, #345 | the migration round-trip drops holds; finalize crashes on legacy holds |
| GrantSpiderFilingAssets B2 bucket | (operator) | account key cannot create buckets; blocks the 130k synopsis render batch |
| Django 6.1 decision | AG#1579 residue | mirror regenerates under the lock now; the bump itself held for Nathan |

---

## §3.10 Late August 2026 — the presses run and the seam goes live (reconciled 2026-08-24)

> Fourth dream-produced pass. The week's through-line was **turning built
> machinery into running production**: the 990-PF facsimile engine finished and
> its 475k-filing drain launched, the 130k fiscal-synopsis corpus completed with
> zero failures, the AG operator seam went from "tokens not minted" to live
> verdicts in production, and the help-centre docs loop closed to a single
> human act (Publish). Alongside it, the kaizen queue drained five items in one
> sitting — the doctrine promotions of the month all trace to measured 4-5×
> recurrences.

### Shipped (2026-08-18 → 08-24)

- **The kaizen quintet drained** (OS#375 → PR #383, OS#327 → PR #385, OS#328
  → PR #387, OS#352 → PR #389 + Fiscus PR#120, OS#329 → PR #390). The
  dispatch playbook now carries the trajectory-note step and a red-proof step;
  "a check that reports success must prove it can fail" entered doctrine with
  a self-audit issue (OS#384); agent cards state the command, not the number
  (rot-resistant form; residue OS#388); `kaizen next` discloses degraded
  clustering above the item and marks counts UNMEASURED; and trajectory
  `[category]` + `promote:` tags are enforced at commit time, forward-only
  (mutation-proven red 19 ways). Three sibling doctrine promotions rode the
  same week from 4×-recurrence clusters: a merged watchdog is not a live
  watchdog (PR #370), an invariant-asserting comment is security surface
  (PR #371), a regression test never seen red is not a regression test
  (PR #373).
- **Operator steps became a Todoist channel** (PR #372) with the closed
  add-then-verify-then-done loop, and the metered-API law got a fail-closed
  guard (OS#376 → PR #377): `grantspider enrich` and friends refuse from a
  Claude session unless explicitly armed.
- **The AG operator seam is live end to end** (OS#392 → PR #393, fix #394 →
  PR #395; producer epic AG#1719). `ag_ops_triage sweep` reads the
  `/internal/ops/` reports with honest `scanned` counts; the first production
  sweep surfaced Nathan's own beta comment, filed it (AG#1737), and recorded
  `responded` through the live verdict endpoint — a measured zero on
  re-sweep. The CLAUDE.md sentence describing exit-2-until-tokens-minted as
  "the state today" is now stale (tokens minted; seam answering).
- **The help-centre docs loop closed** (AG side, steered from here). Nathan
  approved AG#1728 — merged help-draft prose auto-applies to CMS drafts on
  promotion (PR#1732), revising the manual-only posture; the screenshot
  harness became self-healing (seed entitlement per run + misroute-goes-red
  PR#1718, viewport clamp PR#1724, per-route browser contexts PR#1727); the
  admin's three-part "published" illusion was fixed (PR#1730). Publish remains
  the one human act, by design. Account-and-billing draft held — its deletion
  section states the opposite of the shipped flow (AG#1715).
- **The 990-PF facsimile engine completed and the drain launched** (GS#2348
  epic, all legs merged 08-21→08-22). The 1,000-filing canary measured
  ~21 filings/min (965 rendered, 35 fidelity-guard refusals = 3.5%, filed
  GS#2376-2378); the full 475,371-filing drain launched 08-23 from a staging
  worktree (~16 days of laptop runtime, ~785 GB B2 ≈ $5/mo). One real bug
  found on the way: the 200 MB buffered-body cap aborted every large TEOS
  archive as a "transient" httpx_error — a deterministic failure wearing a
  transient's coat (GS#2373 → PR#2374, streaming path).
- **The fiscal-synopsis corpus finished**: 130,047/130,047 rendered to B2,
  zero failures. Every foundation with a 990-PF extract has its branded
  synopsis; the one remaining operator click is `RESEARCH_ASSETS_CDN_BASE_URL`
  on the AG web service.
- **Promotion discipline grew a closing step**: promote merge-commits are
  never absorbed back, so the `main ⊆ staging` invariant reddens as promote
  residue — the back-merge (tree-identical, verified) is now part of every GS
  and AG promote (GS PR#2364, AG PR#1736). The Tuesday AG promote also
  surfaced a self-poisoning staging smoke (demo-seeded org with an empty
  Stripe customer re-captures the smoke user every run — AG#1738/#1739), and
  a GitHub Actions billing outage was caught, funded, and verified green with
  real runs.
- **Sphere I measurement:** AG's Google indexation is at its pre-turn
  baseline — 138 impressions/28d, 0 clicks, and 94 of the 97 surfacing
  foundation pages are pre-#1663 thin-page residue rather than the 9,615-page
  enriched cohort (sitemap re-cut submitted only 08-20). Checkpoint
  mid-September: impressions should migrate onto enriched-cohort URLs.

### Corrections to the §3.9 watch-list

| §3.9 row | Correction as of 2026-08-24 |
|---|---|
| GrantSpiderFilingAssets B2 bucket | **resolved** — synopsis + facsimile PDFs share one B2 bucket; the 130k synopsis batch completed through it |
| Kaizen input quality (OS#329, #352) | **both closed** — tag gate merged (PR #390), degraded-mode honesty merged (PR #389 + Fiscus PR#120) |
| Agent-card rot mechanism (OS#328, #270) | OS#328 closed (PR #387); residue OS#388 (aigranthelper-dev `git stash` instruction) and OS#396 (docs-author card contradicts the #1728 world) |
| Dispatch subagents hang on settings.json (OS#364) | carried; new sibling OS#391 (playbook names only one of the two tags the new gate enforces) |
| All other rows | carried unchanged (OS#363, #362, #360, #358, #350, #349, #334/#345, Django 6.1) |

### Started, not yet landed (August 24 watch-list)

| Item | Where | State |
|---|---|---|
| 990-PF facsimile corpus drain | GS `filing_facsimiles` | in flight, newest-first; restarts must launch from the `facsimile-canary` worktree until the next staging→main promote carries PR#2374 |
| AG#1443 — repoint `get_filing_history` to `filing_history_v` | AG | unblocked; the one dispatch that lights the download buttons for everything already rendered |
| Fidelity-guard refusal classes | GS#2376-2378 | 3.5% of filings held; re-enter automatically once fixed |
| Team-flow smoke state leak | AG#1738, #1739 | re-reds the staging smoke every run until dispatched |
| Publish clicks | (operator) | getting-started + finding-funders drafts await the admin Publish action |
| GSC cohort migration | (measurement) | mid-September checkpoint — enriched cohort should displace thin-page residue |
| Telegraph operator watchdog | (unfiled intent) | the operator session can die silently; a systemd user-timer watchdog with a forced-failure test was designed but not filed |
| docs-author card vs #1728 | OS#396 | card claims drafts "never go through a pull request" — PRs are now the draft write path |

---

## §3.11 End of August 2026 — the guards learn to lex, and Google grades the site (reconciled 2026-08-31)

> Fifth dream-produced pass. Two through-lines. In OverSteward the **guard
> family stopped reading prose as commands** — three hooks now decide from
> lexed argv — and `sow.py`, held under the H2-5 forcing function since May,
> was built the day a manual sync proved the gate had fired. Across the estate
> the week closed with a **measured verdict from Google**: the §3.10
> "mid-September checkpoint" was answered a fortnight early, and harshly — the
> enriched foundation pages are crawled and declined, and the cohort AG could
> actually win is structurally noindexed by its own gate. The self-poisoning
> Stripe smoke that §3.10 flagged was root-caused to the docs harness and closed.

### Shipped (2026-08-25 → 08-31)

- **Kaizen promotion, 6× recurrence** (PR #398): a gate that applies a fix
  (formatter, auto-fixer, generated file) must assert the tracked tree equals
  HEAD *before* any verify marker is written — the mechanism had existed since
  PR #259, the rule had not, and five PRs across three repos relearned it.
  Companion decision: OS#400 (consolidate the six PreToolUse hooks into one
  dispatcher) **declined on measurement** — the per-hook cost was not there.
- **The guards decide from lexed argv.** `guard_main_worktree.py` and
  `guard_trunk_pull.py` refused `gh issue create` bodies that merely
  *mentioned* `git checkout` — five false refusals in one morning while filing
  the defect itself (OS#401 → PR #403, which also stands the primary-checkout
  classification down inside a Claude Code web container).
  `check_destructive_command.py` was wrong in both directions — prose about a
  dangerous command hard-denied, a quoted flag let through (OS#402 → PR #405;
  the quote-masking shortcut deliberately not taken). The family sync that
  followed found `guard_trunk_pull.py` missing from `dev_family.HOOK_MEMBERS`
  (so `/sync-status --family` would report it absent forever), promoted two
  OverSteward-local test files into canon after measuring drift direction
  against canon's git history, and deployed the `sync-repos` systemd units
  (PR #407; `.gitleaks.toml` canon question filed as OS#406). Residue: OS#409
  — a quoted heredoc body containing an apostrophe makes the whole command
  unlexable and the fallback refuses on prose. `/project-status` raised its
  `gh` limit to 500 (PR #404).
- **`sow.py` is built** (OS#408 → PR #411). The H2-5 forcing function fired on
  2026-08-28 when the manual family sync could no longer be absorbed by hand.
  Scoped to the canonical `shared/scripts/dev/` byte-copy family only; four
  authorised contract deviations, each forced by what that sync measured —
  canon's git history replaces the never-created `reports/manifest.json`, a
  throwaway worktree off `origin/<branch>` replaces the branch checkout the
  guard now refuses, a new G9 runs the *target repo's own* ruff inside the
  worktree before committing, and `--verify` is opt-in. Propose-don't-impose
  holds: one PR per context, JSONL audit trail, **never auto-merge**. Open for
  Nathan: whether sow may auto-merge a green byte-copy PR.
- **The steward probe** (PR #414) — a signed `x-steward-probe` header matched
  by a first-position Cloudflare WAF Skip rule, so a session can see a live
  `/foundations/*` page through the managed challenge without weakening it or
  impersonating a client. `probe_url.py` exits 0/1/2 (200 / challenged-or-
  other, measured / token unset, could not look) and reads `cf-mitigated` so a
  challenge and an origin 403 are different findings. Red proven live before
  the rule, green after Nathan installed it (an operator step — the classifier
  refuses the two-repo secrets chain in-session). Motivation was the Mellon
  page fix (GS#2440) ending with the data verified and the page unverifiable
  — "an unacceptable constraint". AG runbook sibling AG#1819.
- **AG Stripe smoke: root-caused and closed** (steered from here, 08-30). The
  dominant driver was never the team-flow invite of §3.10: `Docs Refresh` runs
  on **every push to `main`**, captures against staging with seeding on, and
  its teardown parked the smoke account in "Riverside Community Food Bank
  (demo)" — plan=pro, no Stripe customer — in the tenant DB staging and prod
  share. The pricing CTA branched on plan, the portal correctly refused an
  empty customer and bounced to `/pricing/`, and the smoke timed out waiting
  for stripe.com on every run since 08-26; nothing raised, so Sentry was
  silent. The red-team ordered the fix: harness restores a *declared* home org
  and the smoke asserts its precondition with a named "state leak" diagnosis
  (AG#1830) **before** the product fix (portal only with a Stripe customer,
  AG#1833 — which also closed the comped beta cohort's silent
  'Switch to Consultant' bounce, a revenue leak), plus the onboarding watchdog
  skipping demo orgs (AG#1834). Promoted via AG#1827 and AG#1835 with
  back-merges #1831/#1837; the post-merge Docs Refresh restored the account by
  itself, and the `main` smoke's pricing test went green for the first time
  since 08-26. AG#1777 closed with evidence; residual `main` red is the Gannett
  filing-download box (AG#1832).
- **Crash recovery, 2026-08-30.** A WSL host reboot took the facsimile drain,
  its supervisor and four sessions with it. Segment 3's 7,507 rendered rows
  were written back to Neon early with the service's idempotent `write_back`,
  the supervisor relaunched at 30k segments (its default of 1,000 does not
  match the in-flight manifest), and ten merged worktrees across OS/GS/AG were
  torn down through the doctor; two AG worktrees holding real uncommitted work
  (`admins-critical-alerts`, `consultant-149`) were left in place.
- **Sphere I measurement — the checkpoint answered early.** Half-month
  impressions: May-b 12,253 → Jun 3,066 / 2,023 → Jul 530 / 130 → Aug 48 / 66,
  clicks 170 → 0. The May traffic came from 9,568 *thin* pages (~1.7
  impressions each, long-tail funder names) that the 07-03 noindex gate
  removed on purpose; the 8,018 enriched foundations did not inherit the
  index — of 42 URLs inspected, 1 indexed (the homepage), 28 unknown to
  Google, 13 "Crawled – currently not indexed" including Ford, RWJ and
  MacArthur, crawled the day before after manual requests and still declined.
  Sitemap: 133,240 URLs submitted 08-20, 0 indexed. Cloudflare is innocent —
  Googlebot's crawls succeed (AG#1795 can close on evidence). Then the
  structural finding: the indexability gate admits only *website-derived*
  enrichment, so a foundation enters the sitemap only if it has a website —
  the exact cohort where ProPublica, Candid and its own site already win —
  while the **11,997 mid-tier, no-website, accepts-applications foundations**
  (9,664 with ≥10 grants on file) for which an AG page would be the web's
  primary source can never pass. Keyword Planner went live the same night
  (Google Ads OAuth minted in GCP `the-almoner-analytics`): "grants for
  nonprofits" 8,100/mo, schools 5,400, libraries 2,900; the "how to get
  funding for a nonprofit" cluster ~11k/mo; state cells register in 89 of 500;
  funder-name demand is aggregate (~4.6/mo/name). **Nathan's ruling: Google
  Search is AG's first mega customer** — organic traffic through great tools,
  no ad budget, the prompt generator is not the tool to co-opt. AG#1838–#1841
  filed and the SEO issues re-sequenced; AG#1309 (recrawl mechanism, PR #1842)
  and AG#1710 (state × sector hubs, PR #1843) merged the same night.
- **Sphere II — Special Angel** (wphelper client): Homepage 2 built in WPBakery
  notation and published for iteration, palette taken through two approval
  rounds via the thealmoner.com proof pages (Kelly now reviews alongside
  Suzanne), Slider Revolution mobile and preloader fixes handed over as
  operator steps, and the site-wide recolour scoped to five theme fields plus
  ~20 hard-coded colours.

### Corrections to the §3.10 watch-list

| §3.10 row | Correction as of 2026-08-31 |
|---|---|
| 990-PF facsimile corpus drain | **in flight, relaunched from the primary checkout after the 08-30 reboot** — 95,504 facsimiles across 82,323 foundations (163.7 GB); TY2026 98.8%, TY2025 97.8% done, TY2024 ~31% after segment 3; ~11–12 days of continuous running to the five-year depth, the laptop staying awake being the one real risk |
| AG#1443 — repoint `get_filing_history` | carried; now sequenced behind the winnable-surface work (Phase 2 freshness in the SEO plan) |
| Fidelity-guard refusal classes (GS#2376-2378) | carried — ~2% of renders, re-attempted each pass; whether they get a renderer issue now or after the pass is still undecided |
| Team-flow smoke state leak (AG#1738, #1739) | **root-caused and fixed** — the driver was `Docs Refresh`, not the invite flow; #1739's diagnosis was half-wrong (no hang, no empty-customer Stripe call); #1777 closed |
| Publish clicks | no new evidence this week; carried |
| GSC cohort migration | **checkpoint answered early, negatively** — the enriched cohort did not displace the residue; it is crawled-and-declined, and the premise of the §3.10 row (and of epic AG#1254's baseline) is revised in Shipped above |
| Telegraph operator watchdog | carried, still unfiled |
| docs-author card vs #1728 (OS#396) | carried, open |

### Started, not yet landed (August 31 watch-list)

| Item | Where | State |
|---|---|---|
| AG SEO chain #1838 → #1839 → #1840 → #1334 | AG | dispatching sequentially through the night of 08-30/31, per Nathan's order; then dream, then fiscus |
| Second-tier indexability gate (no-website mid-tier cohort) | AG (#1838–#1841 set) | filed; must be an explicit allowlist tier with a 990-quality bar, phased in ~2,000-page batches on the GSC indexation-ratio canary (#1663's lesson) |
| Weekly indexation-ratio sampler (50 sitemap URLs → coverage histogram) | (intent — verify it is among #1838–#1841) | the KPI instrument; impressions are lagging at this scale |
| SEO instruments' permanent home | `~/.claude/tmp/seo-tools/` | working scripts parked in a perishable location; housekeeping issue filed on AG |
| Lead pages versioned / A/B-tested without a PR per change | AG | Nathan's ask; capability check found only the #1304 canary machinery and the CMS article path |
| Pricing tier for under-$1M nonprofits | (Nathan's ruling) | parked — cuts against the locked $149+seat Consultant lane; decide after traffic exists |
| `sow.py` auto-merge of green byte-copy PRs | (Nathan's ruling) | parked |
| AG staging DB separation | AG STAGING_WORKFLOW § Railway | standing hazard — `Docs Refresh` still mutates prod tenant rows on every merge to `main` |
| Guard lexer apostrophe residual | OS#409 | open |
| `guard_main_worktree` resolves the primary from `CLAUDE_PROJECT_DIR` | (unfiled intent) | refuses safe `git -C <linked-worktree>` switches from another repo's session; second recurrence 08-30 |
| Dream engine: finalize leaves `MEMORY_FULL.md` + untracked in-session memories unstaged; Standing Orders budget refused four consecutive runs | (unfiled intent) | hand follow-up commit every run; worth one engine issue |
| Memory contradiction awaiting a ruling | steward-memory | the 2026-07-05 "SEO deprioritised until product is professional-grade" stance is reversed by the 08-30 thesis; retire it with `dream.py supersede` |
| Two AG worktrees with uncommitted work | `admins-critical-alerts`, `consultant-149` | left in place; decide commit / stash / drop with Nathan |

---

## §3.12 Early September 2026 — the review loop earns its keep, and the home page becomes an instrument (reconciled 2026-09-08)

> Sixth dream-produced pass, over 32 transcripts. Three through-lines. The
> **adversarial review loop** (OS#428) went from a design to a measured
> instrument in one week: its first full day of dispatch returned
> mutation-proven findings on every round-1 review, two GS pickups stopped on
> its own second-BLOCK rule, and its red-team revision landed as PR #466. The
> **Gaudi overhaul** promised for Wednesday 09-02 shipped across all six
> primaries — dead gates made real, warn-tier gates forbidden, 0.3.0 pinned —
> and immediately surfaced its own liability (a file gaudi cannot parse reads
> as clean). And **Nathan's 09-04 verdict on the AG home page** ("boring and
> static") produced, by 09-07, a home page made of admin-editable blocks with
> per-block A/B arms — the estate's first surface designed to be changed
> without a PR. The 09-07 competitive review reframed what AG is for.

### Shipped (2026-09-01 → 09-08)

- **Review loop v2, live and measured.** PR #432 (reviewer agent + deterministic
  input assembly, eval-first), its own BLOCK fix round #441 (OS#440), the CI
  verdict gate #443 (OS#437, scoped by a fixed cutoff — non-retroactivity is not
  a bypass label) with its pins #449 (OS#444), the paragraph-scanned volatile-fact
  guard #451 (OS#442), and the red-team revision #466: the assembler keeps the
  round count in `.review-rounds`, a BLOCK gets one delta re-review, PASS-WITH-
  FINDINGS gets none, a fourth round is refused without a recorded override.
  Doctrine followed the measurement: the PR body carries every round's verdict
  (the final one in the single fence CI reads). **First full day (09-04/05):**
  eight pickups carried a verdict (a ninth ran without the reviewer) across
  roughly eighteen round verdicts; every round-1 finding was mutation-proven and none cosmetic (an
  unmasked seam column, a dropped pytest-timeout that made a 60 s guard inert,
  a permanent 410 on a calendar-dependent condition). GS#2465 and GS#2468 hit
  the second-BLOCK stop and went to Nathan; both merged on 09-05 — #2577 after
  five rounds under two recorded cap overrides, #2587 after his round-3
  authorization. Cost: authors 150k–500k subagent
  tokens per pickup, reviewers 60k–95k per round by self-report — and the
  self-report runs ~2.5× under the harness count, which is why the harness
  number is recorded beside it. Residue filed: OS#454, #459/#460 (dispatch
  agents cannot launch the reviewer; a `.env` symlink left in the author's
  worktree), #467, #468, #470.
- **The Gaudi overhaul (Wed 09-02) landed estate-wide.** OS#424's audit → PR
  #433 (OverSteward's own dead gates can fail; #384, #379, #378), #434 (resolve
  gaudi in the venv, hook the `| tail` recurrer), #435 (cut the instruction load
  by subtraction), #436 (worktrees under `.claude/worktrees/`, typed kaizen
  verdict), #447 (the error tier gates; the inert warn-severity gate is
  forbidden — OS#445), #462 (pin ≥0.3.0, exit 2 on an incomplete run). Siblings:
  AG#1912 (retire the leaking boy-scout ratchet, make the gaudi error gate
  real), AG#1907, GS#2542 (wave 2: tree-wide error gate, ratchet denominator
  from `gaudi count --ratchet`), wphelper#207, fiscus#128, exchequer#20. All six
  primaries on 0.3.0 by 09-05. **Liability found the same week:** 0.3.0 cannot
  parse PEP 758 unparenthesized `except A, B:` and prints "Structurally sound"
  with `examined: true, skipped: []` — the skip reads as a pass and leaves no
  trace in the JSON (gaudi#277). An estate checkout can also hold two gaudi
  versions at once (AG's venv 0.2.2 vs `~/.local/bin` 0.3.0), so local verify
  and CI examine different files.
- **AG home page — from verdict to instrument in three days.** Nathan's 09-04
  rulings: the three-step page is boring and static, getcreo.ai is the
  reference; no social proof, data quality and price are the pitch, headshot
  below the fold; it is a landing page for a buyer, not an SEO page, so ambient
  motion is approved; and **the home page is the estate's A/B surface — its
  sections must be blocks edited and rearranged without a PR**, tracked to GA4
  outcomes. The Wednesday workshop was cancelled because the dialogue settled
  it. Epic AG#1932 built it on what AG already had (the lead-page
  draft/publish/revision workflow, the lead-page cookie hash + server-side GA4
  events, the Playwright capture service): landing blocks #1935 (#1927),
  per-block experiments with impression/conversion attribution #1948 (#1928),
  the walkthrough recorder #1941 (#1929), the "Try it now" sector-list block
  #1952 (#1930), block set v1 — hero loop, computed price pitch, pinned
  walkthrough, consulting, credibility — #1953 (#1931, three review rounds),
  phone/tablet widths #1962 (#1958); promoted 09-07 (#1963). Two invariants the
  loop found outside the diff: a `csrf_token` on the cache-everything `/` puts
  `Set-Cookie: csrftoken` on every visitor and Cloudflare Rule 1 then bypasses
  the edge for every public path (the sanctioned shape fetches the token from a
  `never_cache` endpoint on first focus); and seeding the shared tenant DB is
  visible to production instantly, so the promotion lands first.
- **AG SEO chain, indexation experiment, and the smoke that was never red.**
  The §3.11 chain landed 08-31/09-01: #1842 (recrawl mechanism), #1843 (sector
  hubs), #1844 (national lead pages), #1845 (990-derived second indexability
  tier, bounded rollout), #1848 (Funder Snapshot — then removed from foundation
  pages by hotfix #1883), #1849 (weekly stratified indexation sweep), #1850;
  then the retention experiment #1865–#1869 (cohort, three arms, weekly per-arm
  monitor). Legacy URL shapes 301/410'd (#1949); the 990 cohort refresh bounded
  with its own statement timeout (#1937). **The daily production smoke red
  since 08-26 was never an app defect**: the zone's managed-challenge rule on
  `/foundations/*` served the headless browser a challenge page (AG#1874). A
  Cloudflare Access service token does not clear a bot challenge — they are
  different controls — so the fix is a smoke-owned, path-scoped, header-keyed
  WAF skip rule with its own secret; installing that rule *before* its consumer
  PR landed was caught twice by the reviewer and reverted (never install a
  production bypass ahead of the code that reads it). Reading a Cloudflare
  ruleset raw prints the compared literal into the transcript.
- **AG data and money.** `generation_costs` — priced LLM spend per grant draft
  (#1960, #1959); the report is a floor: FAILED generations persist zero
  tokens though the provider billed them (AG#1961), QA and match explanations
  record none, and the rate card lacks the Sonnet/Opus 4.5 families. Giving by
  Sector as a squarified treemap with the key to the right (#1938, Nathan's
  ruling), chart caps (#1920, #1939), the timing answer when no deadline is on
  file (#1908), the consumer-mirror drift gate over GS's enrichment vocabulary
  (#1909, #1098), expired enrichment badged instead of lost (#1905), the
  ci-light ratchets measuring a real baseline and failing closed (#1907),
  the smoke suite installing its real import closure (#1925).
- **GS data-quality epic #2452 — section 1 closed, section 2 nearly.** Section
  1 (silent loss): #2453–#2461 via PRs #2484–#2491, #2496 (irs_bmf 40-day
  freshness alert), #2500 (recipient resolution + funding rollup + people
  schedule, with coverage ratchets), #2593 (refresh lane: content_hash/etag,
  requeue stale snapshots; part 3 filed as #2592). Section 2 (invisible data):
  #2462 (Part XV submission deadlines into the AG seam, #2514), #2467, #2468
  (#2587 — a second BLOCK on the plural-cue regression, then merged 09-05 after
  Nathan's round-3 authorization), #2465 (#2577, enrichment pathway/disposition
  on `foundations_v`, merged 09-05 after five rounds under two recorded cap
  overrides), #2463
  (#2600:
  25,445 contact names and 6,970 emails live). Remaining: #2464, #2466; section
  3 (#2469–#2481) cannot start until section 2 clears. Alongside: grant source
  precedence — `irs_990` retires the ProPublica archive (#2085 via #2520,
  #2527, #2529); **#2088 measured the grants natural-key collapse (#2594):
  54,002 rows and ~$1.5 B silently folded, a third of colliding pairs with
  different stated purposes** — Nathan ruled on 09-08 to widen the key as
  recommended and the second half was dispatched 09-09; the #2540
  residue pairs re-derived from their source filings, three passes deep
  (#2556, #2560, #2571); the fit-first enrichment prompt (#2533, GS#2510) —
  the re-drain that applies it deferred by Nathan to Tuesday 09-08, after the
  Feeding America grant.
- **GS crawler identity, audited against its own bot page.** The declared
  behaviour was mostly honoured (single egress, UA + From on every request,
  5 s per-host floor, Retry-After, no headless browsers) with two gaps: robots
  groups naming the crawler token were ignored (#2583 → #2588), and a
  Chrome-shaped UA ran against foundation sites while the bot page declared
  that identity unused (#2584 → #2618). Nathan's sequencing: land the robots
  fix before retrying the Cloudflare Verified Bots application; apply as an
  Aggregator, never as an AI Crawler; Web Bot Auth signing is the fast-track
  that sidesteps the IP-list form.
- **The 990-PF facsimile engine is complete; the corpus is the long pole.**
  Epic GS#2348's six legs closed. At 09-05: 207,580 facsimiles of ~475k
  filings (~44 %), 122,271 foundations, 14k–26k/day, ~785 GB in B2 projected.
  The drain writes back once per ~30,000-filing segment, so database recency
  is not a liveness signal; after the 09-04 host reboot the supervisor was
  relaunched and resumed from its local SQLite ledger. The bottleneck is the
  resume path (GS#2398 — a fresh segment re-walks every rendered row), to fix
  before the next relaunch.
- **Research week (09-07), three reports.** *Search*: keep Typesense and fix
  the producer (a bench measurement outranked five research diagnoses);
  Meilisearch is the standby if Typesense ships nothing by year end; convex
  score fusion beats RRF but only behind a judged eval set; the abbreviation
  gap in nonprofit search is unclaimed and OpenSanctions' name vocabulary is
  the schema to copy. *Crawl*: no open-source framework beats the bespoke
  httpx stack; Wayback, not Common Crawl, for archive fallback; nobody in the
  sector crawls foundation websites and the capability GS lacks is Candid's
  news stream. Epic GS#2607 (index frontier) is the write-up — no child
  dispatch until #2452 closes. *Competitors*: **AG-as-a-cheap-Instrumentl is
  dead** — Candid at ~$100 and free for a year to any Gold Seal nonprofit under
  $1 M occupies that ground; the two surviving businesses are the
  Google-findable foundation reference and "the one that does not miss the
  small local foundation" — coverage does not overlap across databases and no
  incumbent claims completeness. Grant Frog already ships AG's thesis and is
  the one to study. **Unasked licensing question surfaced:** PyMuPDF is
  AGPL-3.0 and imported in six GS production modules (GS#2602, needs-input).
- **Sphere II — Special Angel.** Palette approved (blue #0D7AD9, aqua #55D0DC,
  gold #FCC514); the Royal Purple direction is dead; the redesigned homepage
  promoted, the four colour-review pages torn down; giving now runs through the
  CauseVox white-label and PayPal is retired.
- **OverSteward, the rest.** Skill miner (#456, #457): session transcripts
  mined for repeated Bash sequences into SKILL.md drafts. Seen-red doctrine
  gains the ImportError/mutation clause (#420, kaizen 11×). Page judge: seeker
  rubric and groundedness against fixture ground truth (#426, #423). Worktree
  gates must prove which tree Python imports (#416). Ops-triage residue filed
  (#446, #450, #399). This run: 32 transcripts consolidated, the promotion
  pass run degraded (lexical clustering — the Fiscus embeddings extra is not
  installed in the fiscus checkout).

### Corrections to the §3.11 watch-list

| §3.11 row | Correction as of 2026-09-08 |
|---|---|
| AG SEO chain #1838 → #1839 → #1840 → #1334 | **landed** 08-31/09-01 (#1842–#1850); Funder Snapshot then pulled from foundation pages by hotfix #1883 |
| Second-tier indexability gate | **shipped** — #1845 bounded rollout, plus the three-arm retention experiment #1865–#1869 |
| Weekly indexation-ratio sampler | **shipped** as #1849 (stratified sweep) and the per-arm cohort monitor #1869 |
| SEO instruments' permanent home | not verified this pass; carried |
| Lead pages A/B-tested without a PR | **answered** by AG#1932 — landing blocks (#1935) + per-block experiments (#1948) |
| Pricing tier for under-$1M nonprofits | **reframed, still parked** — Candid comps that segment for free; the 09-07 review declares the cheap-tier business dead |
| `sow.py` auto-merge of green byte-copy PRs | carried |
| AG staging DB separation | carried, standing hazard — seeding the shared DB is visible to production instantly (bit again on #1931) |
| Guard lexer apostrophe residual (OS#409) | open, carried |
| `guard_main_worktree` resolves the primary from `CLAUDE_PROJECT_DIR` | unfiled, carried |
| Dream engine: finalize residue / Standing Orders budget | still true — this run's residue committed by hand again; OS#386 (25,000 vs ~17 KB harness read) open; engine issue still unfiled |
| Memory contradiction awaiting a ruling (SEO stance) | **retired this run** with `dream.py supersede` |
| Two AG worktrees with uncommitted work | not verified this pass; carried |
| 990-PF facsimile corpus drain | ~44 % at 09-05; engine complete; GS#2398 resume path is the bottleneck |

### Started, not yet landed (September 8 watch-list)

| Item | Where | State |
|---|---|---|
| GS#2452 section 2 residue, then section 3 | GS #2464, #2466 → #2469–#2481 | both dispatchable; AG companions #1846/#1847 unblock as columns reach production |
| Grants natural-key widening | GS#2088 | measured (54,002 rows / ~$1.5 B); Nathan ruled 09-08 to widen the key; second half dispatched 09-09 (`agent-in-progress`, worktree `dispatch-2088`) |
| GS#2465 / GS#2468 after repeated BLOCKs | GS | both merged 09-05 (#2577 five rounds, two cap overrides; #2587 round 3); worktrees gone; #2468's post-merge corpus refresh and Dagster-history confirmation were never recorded on the issue |
| GS#2510 enrichment re-drain | GS | Nathan's order: Tuesday 09-08 after the Feeding America grant; unblocks AG#1906 |
| Cloudflare Verified Bots application | GS | #2583/#2584 both merged; retry pending — apply as Aggregator; Web Bot Auth well-known paths still 404 |
| PyMuPDF AGPL question | GS#2602 | parked on Nathan |
| Index-frontier epic | GS#2607 | write-up only until #2452 closes and Nathan says go |
| AG home page A/B data | AG#1932 | blocks and arms live since 09-07; no conversion read yet |
| Competitive follow-throughs | (unfiled intent, Nathan's go-ahead) | the twenty-foundation coverage test; an afternoon on Grant Frog; a dated Search Console milestone for foundation-page impressions/clicks |
| AG production smoke skip rule + token | AG#1874 | consumer PR in flight; the rule must follow the code, not precede it |
| AG LLM cost gaps | AG#1961 | FAILED rows and QA/match calls unmetered |
| Dispatch agents → adversarial reviewer | OS#459, #460 | parked on Nathan: sanction headless `claude -p`, or route the review to the operator by design |
| Review-loop residue | OS#454, #467, #468, #470 | open |
| Fiscus embeddings extra | fiscus checkout (unfiled) | `uv sync --extra embeddings` there, not in OverSteward; until then every promotion pass is UNMEASURED |
| AG#1208 foundation-code-15 search interim fix | AG | parked on Nathan |

---

## §3.13 Mid-September 2026 — the plan ladder sells, the account splits, and the machine turns out to be out of memory (reconciled 2026-09-15)

> Seventh dream-produced pass, over 34 transcripts. Three through-lines. **AG
> learned to sell**: the Builder tier shipped as a five-PR ladder in one day,
> promoted twice, and on the same day AG got its own Stripe account — a cutover
> whose blast radius was "every org that ever opened checkout", not "the one
> that paid". **GS found the cohort it was actually enriching**: the expiry cliff
> was a cwd-relative config loader, the refresh it unblocked narrowed 42 of 157
> profiles, and the drain-eligible cohort turned out to be ~1,183 foundations,
> not ~35,000, because a Haiku website verdict gates it. And **the recurring
> "session crashed" pattern was measured** — 24 WSL2 VM reboots against nine
> Windows restarts, three kernel OOM kills, a 990 render worker holding 30.6 GB
> of a 32 GB VM — which is why the AmazonSmile 990-PF killed the drain twice
> before anyone looked at RSS.

### Shipped (2026-09-09 → 09-15)

- **AG Builder tier and the plan ladder (epic AG#1994).** Nathan's rulings
  across the design pass: the tier is **Builder**, $5/month or $49/year, one
  seat, no AI generation; **AI generation is Pro-and-up** (Studio, Applications,
  match analysis — the first AI gate the codebase ever had, the inverse polarity
  of the only existing plan gate); Matches joins the search gate; **Free after
  the trial is read-only** via a lapsed-org middleware; the $5 per-seat charge
  applies only to Builder orgs attached to a consultancy. Five PRs merged to
  staging on 09-11 — vocabulary and access decisions #2004, the AI gate and
  Studio upgrade page #2007, selling Builder #2009, lapsed read-only #2011,
  operator docs #2015 — then the fixes the reviewer and the cutover produced:
  no promotion-code field on Builder checkout #2022 (AG#2020, coupons cannot
  be retroactively restricted), Consultant seat is $50 not $20 #2023 (AG#2021),
  a dead Stripe customer id degrades the portal instead of 500ing #2025
  (AG#2024). Promoted 09-11 (#2027) and 09-14 (#2053, with the GS pin bump
  #1852). Residue: ~70 write controls still render to lapsed orgs (dead, not
  holes — the middleware fails closed); a half-set Builder price is hidden
  from `/pricing/` but still a live checkout target — the cutover doc
  documents exactly that since #1999, but no AG issue covers closing it; the
  Customer Portal is a second path onto a Builder price and
  its dashboard-default configuration is unverified (unfiled). All three are
  on the watch-list below.
- **AG has its own Stripe account (09-11).** Split from The Almoner/Substack
  account; catalogue re-minted; Consultant is **$149/mo + $50 per additional
  seat**, the $50 grandfathered product retired onto a 100%-forever Creator
  coupon. Three defects the rebuild taught: per-seat prices minted as Volume
  instead of Graduated (two Consultant seats billed $100, not $199; the mode is
  immutable, so archive and re-mint in both modes); a coupon's
  `max_redemptions` is immutable, so caps belong on the promotion code; and AG
  mints a Stripe customer the moment anyone opens checkout, so every org that
  ever clicked through carried a stale id under the new key (AG#2024). Two
  settings are Dashboard-only — portal plan-switch products (empty in both
  accounts, which is why the old Pro→Consultant "Switch" opened an empty
  portal) and a coupon's `applies_to`. Stripe's "content creator" compliance
  notice was the **account profile**, not the site: MCC 5815, the Substack URL
  as business website, empty description and support fields, all inherited
  from The Almoner's defaults; the public business name still reads "The
  Almoner, LLC" on AG receipts. The Stripe webhook mirrors every customer in a
  shared account (AG#2017); the webhook price map never reads the legacy
  Consultant setting (AG#2013).
- **The consultancy entity (epic AG#2019), and the review loop's clearest
  ruling.** AG#2030 (Organization.kind + firm wizard) took **three BLOCK
  verdicts on a 20-file PR (#2040)** — the third round found a live privilege
  escalation the single-org fixtures could not see (`request.organization` vs
  `request.user.organization`). Offered a cap-override round 4 or a re-scope,
  Nathan ruled: **re-scope it and fix all of the problems in a second PR.** The
  additive foundation (#2052, five files) passed round 1 on its first try and
  merged 09-13; part 2 is AG#2051, children #2031–#2034. Two rulings inside the
  loop: the wizard creates the consultancy org and sends the user to checkout
  but **never mints consultant status** — that arrives only when the firm's plan
  is actually Consultant (the issue's own acceptance item had asked for the
  unsafe form); and a non-admin held at the firm-setup gate gets a holding
  page naming the admins, never a dead end. The firm is an Organization kind,
  EIN-keyed; today the Consultant plan sits on Golden Harvest Food Bank, a real
  client, so the migration (AG#2034) is not a junk-data cleanup.
- **AG's edge, its hosts, and its own honeypot.** Nathan wanted www gone; the
  ruling landed as **redirect, never delete** — a Cloudflare 301 template with
  the DNS record kept, AG#2018 to pin the canonical host in settings (today
  every host claims to be canonical, which is how the edge held two copies of
  every page). The home page now sends a Cache-Control (#1987, AG#1967) under
  edge-TTL option 1 — never a forced TTL on a page that branches on
  `is_authenticated` and carries a CSRF token; the try-it-now token fetch
  hotfix #1978. **Purge-by-URL does not evict a foundation page**: Cache
  Reserve plus a 7-day edge TTL refills from reserve, so a corrected profile
  (Ford, Food Lion) sat stale for days after the database was right (AG#2012,
  #1988); the 5-minute figure everyone cited is the origin header. The home
  network's 30-day honeypot block was **our own scan** — a scratch script from
  an earlier session followed the hidden nofollow footer trap under
  `chestertron-scan`. The smoke never hands out a magic link twice (#1990,
  AG#1965) and passes the `/foundations/*` challenge with its own credential
  (#1972/#1973, AG#1968; OverSteward #473/#474).
- **AG lifecycle epic AG#2042, red-teamed before filing.** Measured state: 8
  users, 9 organizations, 4 users who signed in and never made an org, **zero
  completed paid checkouts ever** — so the leak this quarter is the wizard and
  the trial cliff, not the cart. Stripe sends no abandoned-checkout mail on its
  own (recovery must be enabled per session, the `expired` event received, and
  the email sent by us). Seven lanes filed #2043–#2049: one fixture-exclusion
  predicate for the three onboarding checks (half the stall firings were our
  own demo and smoke orgs), finish-setup mails, T-7/T-1 trial-expiry mails (a
  plain trial gets nothing before its cliff today), abandoned-checkout
  recovery, an opt-out reusing the digest's signed unsubscribe, a
  `stalled_orgs` ops-seam report with verdicts replacing the Sentry stall
  firing (#2048 — the one cross-repo lane, blocked on OS#475, the sweep's
  `platform_alerts` rows rendering as unknown), and a funnel report.
  **AG#1474 first** — the wizard skips the mission screen when Website
  is blank, so the checklist can be uncompletable and a nag would be wrong.
- **Help docs must reach customers without an operator step.** A price
  correction sat behind a Todoist step while the admin published an older
  draft with the $20 seat rate; Nathan ruled corrections **flow through
  automatically** — AG#2039, a `source_hash` on HelpArticle and a three-way
  import rule per slug. Until it lands, any `docs/help` edit needs `import_docs`
  on Railway recorded as an operator step in the PR body.
- **GS: the grants key widened, and the enrichment cliff root-caused.** GS#2088
  **closed**: part A (#2624, `source_row_ordinal`) promoted 09-09, part B
  (#2634, IRS grant lines keyed on filing position, the 4-tuple UNIQUE dropped)
  promoted 09-10; residue #2623 (two cached filings per period), #2630
  (re-ingest the collapsed pairs), #2632 (the audit describes the old fold).
  The **expiry cliff was a loader defect, not policy**: the TTL config had said
  365 days since July, but the reader resolved it relative to the cwd and fell
  back to a hard-coded 90 — and the Dockerfile never shipped the file at all
  (GS#2629 → #2631; 26,271 rows re-stamped; #2633 files the whole cwd-relative
  `config/*.yaml` class). The refresh cohort with prompt-version idempotence
  (GS#2635 → #2642) then ran 09-09/09-10 and **narrowed 42 of 157 profiles** —
  Ford's became a description of JustFilms because the page selector prefers
  program pages over About and nothing recorded which pages were read (GS#2653
  → #2660: page provenance, a narrowing audit, an armed generation restore, a
  reserved funder page; #2656 closed, #2658 open). GS#2659 → #2673: one active
  generation per (foundation, type), the stacked-generation repair. Sector and
  geography hubs rank only funders open to applications (Nathan's 09-09
  ruling, GS#2637 → #2649/#2650/#2652; AG#1981 consumes it).
- **GS: the cohort that is actually enrichable.** A foundation enters any
  Sonnet cohort only when the Haiku website-verification pass stamped its site
  ok — a conjunct invisible to a shape query. That pass had never run at scale
  (59,633 never verified; 8,364 ok; 4,067 blocked; 2,986 mismatch), so the
  ordinary drain cohort is **1,183, not the 35,102 reported**, and only ~1,850
  of the 9,597 already-profiled foundations are reachable by a refresh. By
  resolution source: DuckDuckGo 45% ok (39% mismatch on the richest
  unverified), IRS-filed URLs 55% ok with almost no mismatches, Brave and
  Wikidata 85% (GS#2648 — the resolver ignores the directory-host list). The
  mismatch repair split wrong-organisation from wrong-pages first: 45 of 239
  and 79 of 509 were the right site's corporate subpages, and a blanket clear
  would have destroyed correct data; agent-returned ids were validated against
  the batch files (four invented UUIDs in the prose summaries). The July
  removal of the name-to-domain affinity gate stands (21% of correct answers
  rejected for 2% of wrong ones); the Haiku judge is its successor.
- **GS: the verification spine and the consistency engine, planned and
  red-teamed.** Nathan's four rulings on the 09-10 enrichment-fidelity plan:
  the deep pass covers giving ≥ $10M (tiers 1–2, ~933 funders), not $100M; the
  consistency engine's first release is **flag-only**, so a failing page is
  fixed before Google recrawls it; the drain stays at two agents; tier 1–2
  pages may carry a visible Programs section after the judge scores it
  (AG#2006). Red team caught a check comparing a profile against its own
  generation's program list (unfalsifiable) and a token-overlap identity check
  that passes the dominant failure class. Epics GS#2667 (spine: #2668
  ready-for-agent, #2669–#2671, decision #2672), GS#2655 (consistency v1),
  GS#2657 (deep pass — a costed, acknowledged exception to the 08-03
  no-per-page-LLM directive, ~31 agent-hours on the Max drain); AG#2005
  consumes the findings. A committed CliRunner test could dial production Neon
  through the click group's `.env` walk-up — GS#2643, with the autouse fixture
  that makes `create_engine` and `psycopg.connect` raise, and a canary.
- **The 990-PF drain: twin "reboots" were the drain OOM-killing WSL.** Two
  relaunches into the same death before the measurement: AmazonSmile's TY2022
  990-PF carries 362,192 grant rows in a 272 MB XML, the statements renderer
  built one unbounded HTML table and WeasyPrint took 30 GB laying it out.
  GS#2665 → #2666 refuses returns above a measured 75,000-row cap in seconds
  and records them as refusals; GS#2678 files the memory bounds. Three
  diagnostics learned the hard way: a log that keeps printing while the ledger
  stalls means one pool worker is stuck; a silent relaunch is the parent
  replaying the ledger through the skip check (GS#2398, still the resume
  bottleneck); a live pid is not progress after a laptop sleep — judge the
  drain by its ledger. The drain was relaunched from a detached **staging**
  worktree (`DRAIN_SRC`) because main lacked the guard; the 09-13 promotion
  carries it, so the next restart drops the override.
- **GS promotions 09-08, 09-09, 09-10 (×2), 09-11, 09-13** (#2619, #2625, #2639,
  #2645, #2661, #2674), each with its back-merge; the 09-08 one carried the
  crawler identity fix (#2618, merged to staging). The `neon-integration` job is a known red on main (GS#2599);
  `ci` is the gate that matters. The GS→AG pin-bump seam runs on two PATs
  (`AG_DISPATCH_PAT` on GS, `BUMP_PR_TOKEN` on AG); both were dead at once,
  and a re-rolled token does not update the secret that holds it.
- **The estate measured its own deaths.** Nathan's "the computer restarted
  again" was the recovery, not the cause: the WSL2 VM rebooted 24 times in four
  weeks against nine logged Windows restarts, with three kernel OOM kills (a
  render worker at 30.6 GB, a python process at 28.9 GB, a Claude Code session
  at 11.7 GB). Nathan confirmed the VS Code "reload session" prompt each time.
  A week of session logs, parsed out of band, put **32% of Fable turn-spend in
  monitor-tick watching** — OS#485 (a Sonnet watch agent absorbs the ticks,
  foreground only) and OS#486 (session registry hooks + tmux resume). Two
  prior rulings to park Fable had never reached `~/.claude/settings.json`,
  which still said `fable[1m]`; switching to a cheaper vendor was evaluated
  and rejected — a flat-rate subscription is not priced per token, the
  competitor does not run the estate's controls, and a cost fix must remove
  the driver.
- **OverSteward, the rest.** TD reference numbers on every Todoist operator
  step (#484 — allocated past completed history, so steps are closed, never
  deleted; ai-assistants#100 for the stale checked-in skill copy). The
  09-01→09-09 reports committed (#476). Review-loop residue filed from a week
  of dispatches: the headless reviewer ran a Django command against the
  primary checkout's prod `.env` (OS#477); gaudi cannot parse PEP 758 and the
  assembler reports those files as measured — seen independently in four
  reviews (OS#479, AG#2050); a teardown dropped a sibling repo's bench
  databases on a shared slug (OS#480); a detached checkout writes `branch=HEAD`
  and restarts the round count (OS#483); ag_ops posts to the www host (OS#481).
  Learned about AG dispatch: `required_status_checks` is empty on both
  branches, so `--auto` merges instantly and the pre-push `make verify` marker
  is the only gate (AG#2041 to deploy the verdict watchdog); assemble the
  review input against `origin/staging`; the dispatch watchdog's default
  windows are a guaranteed false alarm behind AG's 6–7 minute verify. The
  dream: the 09-11 run committed; a 09-14 apply pass wrote 74 files and never
  finalized (this run swept them); finalize leaves the full index unstaged;
  the cycle takes no lock. PyMuPDF (GS#2602) has waited on Nathan since 09-07.
  Google Ads API access moved from developer tokens to Cloud projects
  (ai-assistants#10 is the only consumer, never run live).

### Corrections to the §3.12 watch-list

| §3.12 row | Correction as of 2026-09-15 |
|---|---|
| GS#2452 section 2 residue, then section 3 | #2464, #2466 still open; not dispatched this week — the lane went to the enrichment cliff and the verification spine |
| Grants natural-key widening GS#2088 | **closed** — parts A (#2624) and B (#2634) merged and promoted 09-09/09-10; residue #2623, #2630, #2632 |
| GS#2465 / GS#2468 after repeated BLOCKs | both closed; #2468 still wears `agent-in-progress` and its post-merge steps remain unrecorded; carried |
| GS#2510 enrichment re-drain | **ran** 09-09/09-10 as the refresh cohort (#2635 → #2642) and narrowed 42/157 profiles; repaired via #2653/#2659; the reachable refresh cohort is ~1,850 of 9,597, not the full set |
| Cloudflare Verified Bots application | #2583/#2584 closed; retry not verified this pass; carried |
| PyMuPDF AGPL question GS#2602 | still `needs-input`, unchanged since 09-07 |
| Index-frontier epic GS#2607 | children filed #2608–#2617; no dispatch, by its own rule |
| AG home page A/B data | no conversion read yet; #1987 sends a Cache-Control, AG#1989 (first-touch capture at the edge) filed |
| Competitive follow-throughs | not verified this pass; carried |
| AG production smoke skip rule + token | **landed** 09-08 (#1972/#1973); OverSteward #473/#474 |
| AG LLM cost gaps AG#1961 | open, carried |
| Dispatch agents → adversarial reviewer (OS#459/#460) | open; the headless `claude -p` path is what every dispatch used this week, and it produced OS#477 |
| Review-loop residue OS#454/#467/#468/#470 | all open; joined by #477, #479, #480, #483 |
| Fiscus embeddings extra | not verified; the promotion pass was not due this run |
| AG#1208 | open, `blocked`; carried |

### Started, not yet landed (September 15 watch-list)

| Item | Where | State |
|---|---|---|
| Consultancy entity, part 2 and children | AG#2051, #2031–#2034 | part 1 (#2052) on main since 09-14; the rest scoped, none dispatched |
| Lifecycle epic | AG#2042 → #2043–#2049 | lane 0 (AG#2043) and AG#1474 first; #1474 is `ready-for-agent` |
| Help-doc auto import | AG#2039 | Nathan's ruling; until it lands, `import_docs` is an operator step per `docs/help` PR |
| AG Stripe account profile | Todoist operator steps | public business name, MCC, product description, support email/URL still The Almoner's or empty |
| AG renewal notices | (unfiled) | the cron services never carried the Builder/per-seat price ids; whether any cron runs `send_renewal_notifications` at all is unverified |
| Edge purge that does not evict | AG#2012, #1988, #2018 | prod has no purge token; canonical host still derived from the request |
| Verification spine + consistency engine | GS#2667 (#2668 ready), #2655, #2657, #2672 | plan and red team done; #2668 is the first dispatch |
| Resolver and config classes | GS#2648, #2633, #2643 | directory hosts ignored; cwd-relative readers; the CliRunner walk-up |
| Grants re-ingest | GS#2630, #2623 | the pairs the old key collapsed, from the XML cache |
| 990 facsimile drain | GS#2398, #2678, `DRAIN_SRC` | drop the staging override at the next restart; the resume walk is still the bottleneck |
| `neon-integration` red on main | GS#2599 | known; confirm a red matches it before calling it a finding |
| PyMuPDF licensing | GS#2602 | parked on Nathan since 09-07 |
| Fable spend: watch agent, session registry, settings default | OS#485, #486; `~/.claude/settings.json` | the settings change is an operator step; no PR yet |
| gaudi PEP 758 skip | OS#479, AG#2050 | the assembler must fail closed on a non-empty `skipped` list |
| Sibling-slug teardown, branch=HEAD ledger, prod `.env` reviewer | OS#480, #483, #477 | open |
| Board connections | (unfiled intent, Nathan-originated) | phase 1 is the own-990 officer join against the 1.56M-row `people` table — no data entry, no LLM; gated on the GS#1673 PII barrier |
| Google Ads developer-token sunset | ai-assistants#10 | the OAuth client must belong to the Cloud project that holds the access level; H1 2027 |
| Dream engine residue | (unfiled) | no lock, probes blind to an open dream PR, full index unstaged after finalize, five order-dependent GS tests; the Stop-hook queue never drains (4,012 entries — it hashes the transcript at stop time, the ledger at processing time) |
| exchequer verify exit collapse | exchequer#22 | small; `ready-for-agent` candidate |
| GS#2452 section 2 residue, then section 3 | GS#2464, #2466 → #2469–#2481 | still open; section 3 waits on section 2; AG companions #1846/#1847 unblock as columns reach production |
| GS#2465 / GS#2468 post-merge steps | GS#2468 | closed but still labelled `agent-in-progress`; its corpus refresh and Dagster-history confirmation were never recorded on the issue |
| Cloudflare Verified Bots application | GS | #2583/#2584 closed; the retry (apply as Aggregator, Web Bot Auth) is not recorded anywhere; unverified |
| Competitive follow-throughs | (unfiled intent, Nathan's go-ahead) | the twenty-foundation coverage test, an afternoon on Grant Frog, a dated Search Console milestone — none started |
| AG home page A/B conversion read | AG#1932, #1989 | blocks and arms live since 09-07; no conversion read yet; first-touch capture at the edge filed |
| AG LLM cost gaps | AG#1961 | FAILED rows and QA/match calls unmetered; open |
| Lapsed-org write controls, half-set Builder price, portal path | (unfiled) | ~70 write controls still render to lapsed orgs; a half-set Builder price stays a live checkout target (documented in the cutover doc, not filed); the Customer Portal's dashboard-default configuration is unverified — three residues with no AG issue |
| Index-frontier epic | GS#2607 | children #2608–#2617 filed; no dispatch until #2452 closes and Nathan says go |
| Dispatch agents → adversarial reviewer | OS#459, #460 | open; every dispatch this week used the headless `claude -p` path, which produced OS#477 |
| Review-loop residue | OS#454, #467, #468, #470 | open |
| Fiscus embeddings extra | fiscus checkout (unfiled) | `uv sync --extra embeddings` there; until then every promotion pass is UNMEASURED; not due this run |
| AG#1208 foundation-code-15 search interim fix | AG#1208 | open, `blocked`; parked on Nathan |
| `guard_main_worktree` resolves the primary from `CLAUDE_PROJECT_DIR` | (unfiled, carried since §3.11) | refuses safe `git -C <linked-worktree>` switches from another repo's session; no issue exists — this row is its only record |
| AG session worktrees with uncommitted entries | AG checkout | four session worktrees (admins-critical-alerts, consultant-149, grant-studio-strings, gs-pin-check) each show untracked entries; whether any holds real work is unverified this pass |

---

## §3.14 Late September 2026 — the consultancy becomes real, the deep pass ships, and the controls that were satisfied by failure (reconciled 2026-09-22)

> Eighth dream-produced pass, over 33 transcripts across two cycles (09-19 and
> 09-22). Three through-lines. **AG's consultancy stopped being a plan flag**:
> the firm wizard, the cutover command and the Firm page landed in one week,
> and on 09-21 Nathan's own account was cut over on production — The Almoner
> is now a consultancy organization and Golden Harvest a free client. **GS
> promoted seven times in five days (09-17 → 09-21)** — the verification
> spine, the verdict sink, the deep-pass stack (four PRs, two promotes on
> 09-19), the drain hardening, and the
> facsimile drain survived a worker's death, bounded its memory, and finished
> the 490,667-filing cohort on 09-21. And **three production controls were
> found satisfied by the failing state**: the `grantmaker_status` drain had
> died hourly for nineteen days on a transaction timeout, three hung crawl runs
> had held Dagster's whole queue for eleven hours behind a heartbeat that ticks
> without progress, and every run-failure alert had been dropped for want of
> one variable — while the liveness sweep reported "all 20 accounted for"
> throughout. The customer-facing symptom ("Aldi doesn't show up") was the
> only detector.

### Shipped (2026-09-16 → 09-22)

- **AG consultancy entity, part 2 and children (epic AG#2019).** #2068 (firm
  wizard, firm-setup gate, provisioning on the checkout fix — AG#2051/#2058),
  #2060 (bill the firm a consultant already owns — AG#2057), #2071 (consultant
  access reads the firm's kind + plan; `billing_org_for` everywhere — AG#2031),
  #2072 (`migrate_consultant_home`, dry-run-first, with the cutover runbook —
  AG#2034), #2076 (client staff choose Pro or Builder at invite-accept —
  AG#2032), #2078 (consultant-initiated access request — AG#2033), #2086/#2087/
  #2089/#2097 (Consultant price refused for non-admins; one organization per
  Stripe customer via a partial unique index; portal and cancel interstitial
  admin-only). Promoted 09-21 (#2126). **The cutover ran on production the
  same day (TD27)**: The Almoner is Nathan's consultancy home with the Creator
  coupon (100% off, forever) on the Consultant subscription; Golden Harvest
  dropped to `free`. Found on the way: Golden Harvest's `stripe_customer_id`
  held a *subscription* id where a customer id belongs — repaired by hand
  before the apply, guard filed as AG#2134. The **Firm page** (AG#2135,
  #2136) followed on staging that evening — the fiscal section had reused a
  form whose blank EIN is the "setup unfinished" marker, so one save would
  have gated the whole firm; the reviewer caught it.
- **AG foundation surfaces gate on `grantmaker_status` (AG#1216 hotfix
  #2142 → main, #2144 back-merge, 09-21).** Closes AG#1208 after its fifth
  beta report ("The Community Foundation for Greater Atlanta"); 13,660 code-15
  grantmakers, 1,128 of them community foundations, become reachable by name.
  The GS-owned `ag_research.match_foundations` semantic arm still bakes
  `foundation_code <= 4` (GS#2761), nine older `FoundationView` columns had no
  migration (AG#2141 — Django never autodetects field changes on unmanaged
  models), and the last miss on Nathan's literal spelling is Typesense dropping
  tokens right-to-left with no stopword set (AG#2145 → GS#2762).
- **AG help centre publishes on the promote (AG#2098, #2105/#2107).** Drafts
  are PR-gated and the publish refuses an uncaptured screenshot; screenshots
  moved to their own B2 bucket. Four articles reconciled against the enforced
  roles and the four-tier ladder (#2109, #2110, #2114, #2118, #2121).
- **AG research page.** Board roster bound to IRS rows; site staff render as
  name + role beside the funder's general inbox — Nathan's 09-17 ruling, never a
  personal email or extension (#2124, AG#2116). Sticky "On this page" rail
  (#2117, AG#2075). Funder type label and filings heading derive from the
  seam, not a hard-coded "Private Foundation / 990-PF" (#2113). Every hub-listed
  funder is open to applications, counts from rendered rows (#2084). Website
  rendered only when trusted (#2081). Nightly Stripe smoke over the whole price
  catalogue (#2100, AG#2016) — red until TD41 set the six test-mode ids on
  09-21, then green.
- **AG matchmaker golden set (AG#1678, #2139).** Nathan's 25 in-app grades
  exported from production; the regression gate is live at its honest
  baseline — **Spearman −0.11** between the heuristic score and his grades, so
  the scorer ranks his strong funders below his wrong ones. Filed as AG#2138
  with the three signals his notes point at (service-area containment,
  unsolicited-application policy as a veto, precedent as the strongest
  positive) — the Stage A answer, and it says re-weight before any model.
- **GS verification spine, phases 1–2 + the verdict sink (GS#2667 stack).**
  Verdict vocabulary (#2681), deterministic pre-checks before Haiku (#2682),
  admission by stage verdict (#2686), disposition-story and sparse-source
  gates as flagged verdicts (#2688), `verification_records` append-only sink
  (#2693/#2694/#2702), every remaining status writer recording (#2720),
  `ag_research.verification_v` with the reader-privilege correction
  (#2710/#2715). Promoted 09-17 (two migrations, #2705) and 09-17b (#2716).
- **GS deep-pass stack (GS#2697 → #2736–#2739), promoted 09-19.** Cohort
  predicate + Stage 0 admission (#2742), programme site columns and people
  provenance (#2743), funding restrictions / site contacts / blank-only
  phone-address / the $ gate (#2744), per-page programme inventory (#2747).
  Nathan's three rulings on the way: **no country bound** ("we're going to add
  other countries"), the philanthropy gate dropped (it cut 850 of 9,631
  grantmakers), and the migration PR covered by his 09-17 standing promote
  authorization. The 09-19 promote is what reddened the next AG promotion
  (below).
- **GS facsimile drain: survives, bounded, done.** A worker's death ends one
  filing, not the drain (#2729); memory bounded so an OOM kills a render worker,
  never the VM (#2680); statement layout chunked (#2733, GS#2727); supervisor
  breaker (#2732). Promoted 09-18 and 09-18b. After the 09-20 VM death
  mid-segment 15, the 22,412 rendered-but-unsynced filings were flushed
  through the drain's own `write_back` (B2 headed first: 22,412 present, 0
  mismatches) and the engine relaunched; **cohort exhausted 00:36 local
  09-21** — `filing_facsimiles` at 469,924 of 490,667, the 20,743 uncovered
  almost entirely the TY2018/2019 form-map gap. Epics GS#2329/#2384 closed.
- **GS corporate-direct registry and the resolver deny-list.** ALDI (GS#2696/
  #2721, #2725) — corporate-direct rows carry `website_source='operator'`;
  registry-authored `grantmaker_kind` survives the classifier (#2723); twelve
  directory hosts filtered before top-1 (#2685, GS#2648) plus `grantwriters.org`
  and `upstategiving.com` (#2768, 09-22). Blank address/ZIP backfilled from
  the BMF and the CoF locator (#2704). TD34 ran the backfill and the ALDI
  ingest on prod 09-21 — Salesforce's 302 exposed that the connector follows no
  redirects (GS#2758).
- **GS prod data repairs by Nathan's hand (09-21).** TD13 cleared the 417
  mis-resolved websites from the 09-10 report (206,003 links retired; 0 refilled
  by the resolver since); TD14 restored Ford Foundation's June profile rows —
  the JustFilms residue in the nine in-place `foundations` columns is GS#2659's
  re-enrichment, by design of the restore.
- **OverSteward: the Fable split and its cards.** `architect` (Fable, read-only
  by its own PreToolUse hook — #491/#496, OS#490/#492), `watch` (Sonnet, absorbs
  monitor ticks — #489, OS#485), session registry hooks + boot resume (#488,
  OS#486), dev cards launch the reviewer headlessly with the exact stdin form
  (#495). Estate Board read side and decision cards (#513, #515). `docs-author`
  delivers PR-gated drafts (#517, OS#396). `railway_cron.py` provisions a cron
  service cloned from a sibling — TD4 became one command (#519, OS#518).
  Design bench publishes renders to `ab.aigranthelper.com` with judge
  manifests (#521, OS#422); the compare judge honours the seeker rubric and
  per-side groundedness (#520, OS#427). Doctrine: auto-delete on merge
  retargets children and a stack is cleaned up by its last PR (#507/#508/#512 —
  measured with fixtures #508/#509); a surviving test indicts the mutant before
  the test (#503, six trajectory notes across three repos). Secrets registry
  carries the cache-admin token (#524, TD26). CCCF-vs-Hinchilla report behind
  the deep-pass stack (#523).
- **Thankathon scaffolded (09-21).** Golden Harvest's donor-calling tool —
  Django 5.2 on Railway, DonorPerfect read-only over its SQL-over-HTTPS XML API
  with a connector that can only ever send `SELECT`, nightly XLSX report that
  claims outcomes by FK rather than a time window. Private repo, root commit
  green on Postgres CI, draft PR #13 (models) and issues #1–#11 await the work
  laptop; OS#525 registers it here. Named Thinkathon for its first hours; TD44
  (DonorPerfect key) and TD45 (Golden Harvest Railway workspace) still wear
  that title.
- **Operator steps: sixteen closed in one sitting (09-21).** TD27, 30, 32,
  33, 34, 41, 16 (Access bypass for the staging Stripe webhook — staging
  webhooks can now deliver), 26, 17, 9 (`ag_visitor` cookie bypasses the
  homepage cache), 10 (price-pitch experiment Running — AG#1931), 13, 14, 12,
  15 (`nathan@aigranthelper.com` → Proton), 1. Exchequer's September ledger
  now computes ≈ $468/month (Neon $125, Railway $137, Anthropic $200, Hetzner,
  B2) before the Registrar and Stripe-fee rows. TD26's token settled AG#2012's
  first hard evidence: on this zone a **files** purge is accepted and evicts
  nothing, a **hosts** purge evicts in seconds, and Cache Reserve was not the
  culprit.

### Corrections to the §3.13 watch-list

| §3.13 row | Correction as of 2026-09-22 |
|---|---|
| Consultancy entity, part 2 and children | **shipped** — #2068, #2060, #2071, #2072, #2076, #2078 on main since 09-21; cutover applied on production (TD27); Firm page AG#2135 on staging |
| Lifecycle epic AG#2042 → #2043–#2049 | not verified this pass; carried |
| Help-doc auto import AG#2039 | **superseded** by AG#2098 (#2105): drafts publish on the promote to main; `import_docs` is no longer a per-PR operator step |
| AG Stripe account profile | not verified this pass; carried |
| AG renewal notices | unverified; carried |
| Edge purge that does not evict AG#2012 | **root cause narrowed** — files purge inert, hosts purge evicts, Cache Reserve exonerated; the key-mismatch question and its three probes are on the issue; `purge_zone` command filed as AG#2133 |
| Verification spine + consistency engine GS#2667 | phases 1–2 and the sink **shipped and promoted** 09-17; GS#2657 **closed** (its deep-pass stack GS#2697 promoted 09-19); #2655/#2672 not verified |
| Resolver and config classes GS#2648 | #2685 shipped the directory-host filter; #2633/#2643 not verified |
| 990 facsimile drain GS#2398, #2678 | **backlog done** 09-21; GS#2398 re-scoped as the keep-current prerequisite (→ #2759 → #2760); the TY2018/2019 form maps are the next coverage build |
| PyMuPDF licensing GS#2602 | **ruled 09-18** — option 3, the permissive stack (pypdf + pdfplumber to read, reportlab + pypdf to write); PyMuPDF rejected |
| Fable spend: watch agent, session registry, settings default | #489, #488 shipped; the session runs on Opus and delegates planning to the `architect` card (Fable) — the settings change landed 09-16 |
| gaudi PEP 758 skip OS#479, AG#2050 | still open; the skip was rediscovered on `apps/research/views.py` and `typesense_search.py` this fortnight — gaudi itself, not only the assembler |
| Sibling-slug teardown, branch=HEAD ledger, prod `.env` reviewer OS#480/#483/#477 | open, carried |
| Dream engine residue | unchanged; the two 09-19/09-22 cycles ran clean (18 + 15 transcripts, 0 holds) |
| exchequer verify exit collapse exchequer#22 | not verified; exchequer #23 (pip-audit anyio CVEs) and #24/#25 (September amounts) merged 09-21 |
| Cloudflare Verified Bots, competitive follow-throughs, AG LLM cost gaps, lapsed-org residue, index-frontier epic, Fiscus embeddings | not verified this pass; carried |
| Grants re-ingest GS#2630, #2623 | not verified this pass; carried |
| `neon-integration` red on main GS#2599 | not verified this pass; carried |
| Board connections (unfiled intent) | no issue filed; carried as a row |
| Google Ads developer-token sunset ai-assistants#10 | unchanged; H1 2027; carried |
| GS#2452 section 2 residue, then section 3 | not verified this pass; carried |
| GS#2465 / GS#2468 post-merge steps | not verified; carried |
| AG home page A/B conversion read AG#1932, #1989 | no conversion read recorded this pass; the price-pitch experiment (AG#1931) started 09-21 is a second experiment on the same surface; carried |
| Dispatch agents → adversarial reviewer OS#459, #460 | open; every dispatch this fortnight used the headless `claude -p` path; carried |
| Review-loop residue OS#454, #467, #468, #470 | open; carried |
| `guard_main_worktree` resolves the primary from `CLAUDE_PROJECT_DIR` | **the §3.11 row was wrong about the mechanism** — the 09-22 review fed the hook PreToolUse JSON directly: it has never read `CLAUDE_PROJECT_DIR` (`git log -S` over its whole history is empty) and does not over-refuse; the real defect is the opposite — `_is_branch_op` requires `argv[1]` to be `checkout`/`switch`, so any `git -C <path> checkout\|switch` passes, and the primary checkout can be switched from any cwd via `-C` (rc=0 measured in all three byte-identical deployed copies). Still unfiled; carried as a corrected row |
| AG#1208 foundation-code-15 search interim fix | **closed** — the interim fix was never needed; AG#1216's hotfix (#2142) is the proper resolution Nathan asked for on 07-09 |
| AG session worktrees with uncommitted entries | five session worktrees remain in the AG checkout from other lanes as of 09-22; whether any holds real work is unverified |

### Started, not yet landed (September 22 watch-list)

| Item | Where | State |
|---|---|---|
| `grantmaker_status` dirty-drain batching | GS#2764 | fails every hour since 09-02 on Neon's 600 s `transaction_timeout`; 101,125 dirty rows, 3,090 with no verdict, all invisible to AG; the first GS dispatch owed |
| Dagster queue saturation and the missing `max_runtime` tag | GS#2765 | queue freed 02:19 UTC 09-22 by redeploy + the 45-minute zombie reaper (Dagster's own `run_monitoring` is inert on `DefaultRunLauncher`); the tag fix not dispatched |
| Dagster run-failure alerts dropped | GS#2766, TD46 | `dagster-code` lacks `GRANTSPIDER_SMTP_PASSWORD`; the classifier refused even the Railway reference form, so it is Nathan's click |
| Liveness measures containers, not work | (unfiled) | "all 20 accounted for" held through a 19-day dead drain and an 11-hour starved queue; a queue-depth or `max(<computed_at>)` line in the sweep is the gap |
| Keep-current cadence for IRS drops | GS#2398 → #2759 → #2760 | scoped, **held until Wed 09-23**; measured gap 11,187 filings (6,904 in the unfetched `2026_TEOS_XML_08A`, 4,283 in archives already on disk that the watermark ingest skipped) |
| Form 990 facsimile | GS#2763 | epic filed 09-21 (THDF II as the evidence); spike first, after Wednesday |
| Foundation media tracking | (memory pointer) | Fable planning research epic for Wed 09-23 — start from the GDELT `foundation_news` pipeline |
| Meta corporate giving via ChangeX | GS#2767 | registry entry + the sponsor↔administrator link; not dispatched |
| Test fixtures live in production | GS#2722 | Pathway Test Corp. et al. reachable through AG search; scoped, prod apply is a live-session step |
| AG feedback-triage design | (unfiled, Nathan-originated) | Nathan's ruling: a correction is a pinned override with provenance, never re-derived from the 990 ("the 990s are sometimes where the errors come from"); `foundation set` already is that override; classifier's home (Max session vs Grok Bot) undecided; first confirm `/ag-triage` sweeps at all |
| AG residue from the hotfix and the train | AG#2127, #2132, #2133, #2137, #2140, #2141, #2145 → GS#2761, #2762 | render `funding_restrictions`; Smoke ↔ Docs Refresh race (twice on 09-21); `purge_zone` CLI; nplusone 500 on section POSTs; `grantmaker_kind` facet; unmigrated mirror columns; Typesense stopwords |
| AG#2134 `sub_` guard on `stripe_customer_id` | AG#2134 | `ready-for-agent` |
| Matchmaker re-weighting | AG#2138 | Stage A finding; five more grades reach the binding 30; "added" labels would measure retrieval recall, which nobody has |
| Promotion train: check the GS end first | (memory, `ag-promotion-mechanics`) | merge the bot's pin-bump draft before cutting the AG promote; smoke green before the purge |
| Thankathon build | thankathon #1–#11, OS#525 | connector, pull, distribute, volunteer pages, export, nightly report, retention, security, Railway, DB role; TD44/TD45 pending |
| exchequer lacks the doctor | (unfiled, sync-status) | `worktree_doctor.py` absent; capture check done by hand 09-21 |
| Steward probe challenged on `/foundations/*` | OS#526 | 403 "Just a moment" with the token on 09-22; the skip rule needs re-checking |
| Cache-admin token and AG#2012's key-mismatch probes | AG#2012 | token minted and registered (#524); the three probes on the issue not yet run |
| Operator steps remaining | TD20 (due 09-30), TD11, TD6, TD25, TD3, TD38, TD44, TD45, TD46 | Google Ads pair, two customer emails, GSC batch, Securly rule, Thankathon pair, SMTP variable |
| `verification_records` at zero rows | (memory) | consistent with #2695 post-dating the last correction; wrong if a verify-websites run has happened since — check after the next run |
| Nightly Stripe smoke | AG#2016 | green from 09-21 (TD41); watch the first unattended night |
| Grants re-ingest | GS#2630, #2623 | the pairs the old key collapsed, from the XML cache; not verified this pass |
| `neon-integration` red on main | GS#2599 | known; confirm a red matches it before calling it a finding |
| Board connections | (unfiled intent, Nathan-originated) | phase 1 is the own-990 officer join against the `people` table — no data entry, no LLM; gated on the GS#1673 PII barrier; the 09-19 roster binding (#2124) is the first step on the AG side |
| Google Ads developer-token sunset | ai-assistants#10 | the OAuth client must belong to the Cloud project that holds the access level; H1 2027; TD20 (due 09-30) is the ownership check |
| GS#2452 section 2 residue, then section 3 | GS#2464, #2466 → #2469–#2481 | not verified this pass; Nathan's 09-19 directive (every foundation gets the community-foundation data quality) names #2452 as the vehicle |
| GS#2465 / GS#2468 post-merge steps | GS#2468 | closed but its corpus refresh and Dagster-history confirmation were never recorded; not verified |
| AG home page A/B conversion read | AG#1932, #1989 | no conversion read yet; the price-pitch experiment (AG#1931) is Running since 09-21 on the same surface |
| Dispatch agents → adversarial reviewer | OS#459, #460 | open; the headless `claude -p` path is what every dispatch used |
| Review-loop residue | OS#454, #467, #468, #470 | open |
| `guard_main_worktree` is blind to `git -C` | (unfiled, carried since §3.11 under a wrong description) | `_is_branch_op` only classifies `argv[1] in {checkout, switch}`, so `git -C /home/natha/OverSteward checkout -b x` from any cwd passes the guard — a bypass of the primary-checkout control in OS, AG and GS (measured 09-22 by the adversarial reviewer); the fix is its own PR with a red pin on `_is_branch_op(["git","-C","/x","checkout","-b","y"])`; no issue exists — this row is its only record until the waking session files it |

## §3.15 End of September 2026 — the fifth sweep, and find-website learns to distrust its own agent (reconciled 2026-09-29)

> Ninth dream-produced pass, over the 09-29 cycle's 13 transcripts (eight of
> them adversarial-reviewer verdicts on GS find-website PRs). Two
> through-lines. **OverSteward gained its fifth session-start sweep**:
> `/stage-health` reads GrantSpider's `dq health --json`, the answer to §3.14's
> finding that liveness counts containers, not work. It shipped late on 09-24
> and was hardened three times within the next sixteen hours: once for an
> honest headline, and twice because the laptop behind the VPN cannot reach
> Neon. **GS's find-and-confirm pipeline
> was reworked in one day (09-28)**, closing five issues:
> - the identity check alone confirms, and the agent's quote becomes advisory;
> - refusals were added for directory, gift, article and trade-down pages;
> - a deterministic stored-URL fallback was added.
>
> Three of those round-1 reviews measured defects that the precision keep-set
> could not see: false refusals of a foundation's own site, and a stored site
> written off for good.

### Shipped (2026-09-23 → 09-29)

- **`/stage-health`, the fifth sweep (OS#536 → #537, 09-24).** It reads
  `grantspider dq health --json` (schema 1) and passes its exit code through
  unchanged. Every RED row gets `fixed`, `filed` or `known`, with no `later`.
  - The headline states canaries as evaluated / expected / failed and never
    reads "N evaluated" as green (#539, OS#538).
  - When the laptop cannot reach Neon, it falls back to `railway ssh` into the
    production service (#541, OS#540). It also falls back when the local
    producer dies connecting before printing any document, which is the GS
    migration-head guard's traceback (#543, OS#542).
  - Found on the way: production could not read its own thresholds file.
- **AG ops: `platform_alerts` is a measurement, not a verdict queue (#532,
  OS#399).** It closes the #446/#450/#475 duplicates. A queue row with no `id`
  now fails the contract with exit 1, where it used to print `? unknown`.
- **Review doctrine, PR A of OS#534 (#535, 09-24).** Four rules in
  `pr-workflow.md`:
  - plan first, and size each PR to clear review in one round;
  - check every claim a comment makes before round 1;
  - never edit the branch while a review runs;
  - read the rows a rate rests on.
  The tooling half (PR C) and the `shared/` deploy are still owed.
- **GS find-website rework (09-28).**
  - GS#2937: an acronym confirms only when every name token is on the page.
  - GS#2945: the identity check alone confirms, and the quote gate is retired
    under Nathan's option A of 09-28.
  - GS#2954: refuses company-directory and gift/donor-recognition pages.
  - GS#2956: refuses a same-host trade-down from a correct stored page.
  - GS#2958: a deterministic stored-URL fallback when the blinded agent says
    "no website".
  - Round-1 reviews measured false refusals on acronym-domain community
    foundations (`gcfdn.org/giving/`), on a named subpage replaced by the
    foundation's own root, and on foundations named "Story" or "Press".
  - On 09-28 they also measured that an unanswered fetch of the stored URL,
    when the agent had proposed it, is written off permanently.
  - All were verdicts of PASS-WITH-FINDINGS. Whether each fix landed with its
    red mutant is recorded in each PR body and was not re-verified here.
- **GS CI cost guards (GS#2944, 09-28).** A 60 s per-test `pytest-timeout`,
  `timeout-minutes` on every job, and a ceiling on the tests step: this is
  Nathan's 09-28 law against long-running CI tests. The ">300 s never in the
  `ci` selection" rule was unenforced at review.
  - The merge adds a pytest ini option under `--strict-config`, so the shared
    primary venv must be synced before local pytest runs there.
- **GS `LocalRateLimiter` first request no longer sleeps (GS#2914, 09-28).**
  The limiter's monotonic start made the first request wait until uptime
  exceeded the delay: up to an hour after a reboot.
- **GS `neon-integration` red on main closed (GS#2599, 09-26).**

### Corrections to the §3.14 watch-list

Every §3.14 watch-list row, in order:

| §3.14 row | Correction as of 2026-09-29 |
|---|---|
| `grantmaker_status` dirty-drain batching GS#2764 | **still open**; a week after it was called "the first GS dispatch owed", it has not been dispatched |
| Dagster queue saturation GS#2765 | still open; a second zombie-reaper kill (`givefreely_website_hourly_job`) came in from Sentry as GS#2941 |
| Dagster run-failure alerts GS#2766, TD46 | still open; TD46 is still in Todoist, past its 09-22 due date |
| Liveness measures containers, not work | **answered** by `/stage-health` (#537–#543); the liveness sweep itself is unchanged |
| Keep-current cadence GS#2398 → #2759 → #2760 | all three open; the hold until Wed 09-23 has passed with nothing merged |
| Form 990 facsimile GS#2763 | open; carried |
| Foundation media tracking | no issue filed and not raised in any transcript this pass; carried |
| Meta corporate giving GS#2767 | open; carried |
| Test fixtures live in production GS#2722 | open; carried |
| AG feedback-triage design | not verified this pass; carried |
| AG residue AG#2127, #2132, #2133, #2137, #2140, #2141, #2145 → GS#2761, #2762 | all nine still open; carried |
| AG#2134 `sub_` guard | open; carried |
| Matchmaker re-weighting AG#2138 | open; carried |
| Promotion train: check the GS end first | a practice, not an item; still standing (memory `ag-promotion-mechanics`) |
| Thankathon build, OS#525 | OS#525 open; TD44 is gone from the open steps, and TD45 and TD53 (Resend) remain; a local demo ran from `~/thankathon-demo` in this window, reachable only from this machine |
| exchequer lacks the doctor | not verified this pass; carried |
| Steward probe challenged OS#526 | open; carried |
| Cache-admin token and AG#2012's probes | AG#2012 open; whether the probes were run is not verified; carried |
| Operator steps remaining | TD44 is no longer open; TD3, TD6, TD11, TD20 (due 09-30), TD25, TD38, TD45, TD46 are still open, and TD51, TD53, TD56, TD60 and TD61 were added |
| `verification_records` at zero rows | not re-measured; find-and-confirm runs since 09-27 should have written rows; carried |
| Nightly Stripe smoke AG#2016 | the issue **closed** 09-18; whether the first unattended nights passed was not verified this pass; dropped as a tracked row |
| Grants re-ingest GS#2630 | open; carried |
| `neon-integration` red on main GS#2599 | **closed** 09-26; dropped |
| Board connections | no issue filed, and GS#1673 (PII barrier) is still open; carried |
| Google Ads developer-token sunset ai-assistants#10 | open; TD20 is due 09-30; carried |
| GS#2452 section 2 residue, then section 3 | #2452, #2464 and #2466 open; carried |
| GS#2465 / GS#2468 post-merge steps | still unrecorded; carried |
| AG home page A/B conversion read | the epic AG#1932 **closed** 09-18; no conversion read appears in any transcript; carried |
| Dispatch agents → adversarial reviewer OS#459, #460 | open; carried |
| Review-loop residue OS#454, #467, #468, #470 | open; carried. OS#544 was added on 09-25: the reviewer leaks scratch worktrees and bench databases |
| `guard_main_worktree` is blind to `git -C` | still no issue; carried |

### Started, not yet landed (September 29 watch-list)

| Item | Where | State |
|---|---|---|
| Government lane in the matchmaker | AG#945 | slated for **Wed 09-30**. The July plan is stale because AG's copy of the opportunities omits the vectors, so an architect rescope comes first, then a dispatch |
| Duplicate, query-carrying canonicals on hub pages | AG#2228 | filed 09-28 from a Gemini page review; its other claims were artefacts of a fetch blocked by Cloudflare |
| Hub rankings carry funders that are not open to applications | GS#2940 | 17 funders across about 70 hub pages. AG's guard hides them, so each list runs one short. Customer-facing |
| Weekly indexation read aborts on one GSC 500 | AG#2224 | the week's reading was lost at 233 of 1,000 |
| `blocklist list` DetachedInstanceError | GS#2939 | filed from Sentry |
| Hand-typed `db scratch` typos reach Sentry | AG#1743, GS#2166, GS#2345 | about 25 noise verdicts so far, which is a case for moving these up |
| Find-website residue from the 09-28 reviews | GS find PRs | confirm each fix landed: gift pages on acronym domains; the article rule with no "story"/"press" exemption; the stored-URL write-off; dry-run lines that cannot mark a stored confirmation |
| Find-and-confirm on the 53k unverified | TD61 | waits on Nathan's authorization |
| GitHub Actions billing refuses CI jobs | TD60 | was due 09-27; still open |
| `workflow_registry.md` still describes the retired quote gate | GS | regenerate it from the primary checkout |
| Review tooling, PR C of OS#534 | OS#534 | open; the deployed `shared/` still lags |
| `grantmaker_status` dirty-drain batching | GS#2764 | fails every hour on Neon's 600 s `transaction_timeout`; still no dispatch |
| Dagster queue saturation, alert variable, zombie reaps | GS#2765, GS#2766/TD46, GS#2941 | open |
| Keep-current cadence for IRS drops | GS#2398 → #2759 → #2760 | scoped, not built |
| Form 990 facsimile | GS#2763 | epic; spike first |
| Foundation media tracking | (memory pointer) | Fable research epic; start from the GDELT `foundation_news` pipeline |
| Meta corporate giving via ChangeX | GS#2767 | not dispatched |
| Test fixtures live in production | GS#2722 | the production apply is a live-session step |
| AG feedback-triage design | (unfiled, Nathan-originated) | a correction is a pinned override with provenance; where the classifier lives is undecided |
| AG residue from the hotfix and the train | AG#2127, #2132, #2133, #2137, #2140, #2141, #2145 → GS#2761, #2762 | open |
| AG#2134 `sub_` guard on `stripe_customer_id` | AG#2134 | `ready-for-agent` |
| Matchmaker re-weighting | AG#2138 | the Stage A finding; five more grades are needed to reach the binding 30 |
| Thankathon build | thankathon #1–#11, OS#525 | TD45, TD53 pending |
| exchequer lacks the doctor | (unfiled, sync-status) | `worktree_doctor.py` absent |
| Steward probe challenged on `/foundations/*` | OS#526 | the skip rule needs re-checking |
| AG#2012's key-mismatch probes | AG#2012 | not yet run |
| Operator steps remaining | TD3, TD6, TD11, TD20, TD25, TD38, TD45, TD46, TD51, TD53, TD56, TD60, TD61 | 13 open |
| `verification_records` row count | (memory) | re-measure after the find-and-confirm runs |
| Grants re-ingest | GS#2630 | the pairs the old key collapsed |
| Board connections | (unfiled intent, Nathan-originated) | own-990 officer join; gated on GS#1673 |
| Google Ads developer-token sunset | ai-assistants#10 | H1 2027; TD20 is the ownership check |
| GS#2452 section 2 residue, then section 3 | GS#2464, #2466 → #2469–#2481 | open |
| GS#2465 / GS#2468 post-merge steps | GS#2468 | corpus refresh and Dagster-history confirmation still unrecorded |
| AG home page A/B conversion read | AG#1931 experiment | no read yet |
| Dispatch agents → adversarial reviewer | OS#459, #460 | open |
| Review-loop residue | OS#454, #467, #468, #470, #544 | open |
| `guard_main_worktree` is blind to `git -C` | (unfiled) | `_is_branch_op` only classifies `argv[1] in {checkout, switch}`; the fix needs a red pin on `_is_branch_op(["git","-C","/x","checkout","-b","y"])`; this row is still its only record |

## §3.16 Early October 2026 — an outage traced to a cache, a mobile train, and the deep pass reaches the community foundations (reconciled 2026-10-06)

> Tenth dream-produced pass, over the 10-06 cycle's 9 transcripts (five of them
> adversarial-reviewer verdicts). Three through-lines. **AG had a real
> production outage on the night of 10-03/04**. Two causes were traced: every
> home-page render rewrote one `django_cache` row, and per-foundation
> `{% cache %}` fragments churned the 300-entry database cache at about 65 MB
> of WAL every 5 minutes. It was fixed and hotfixed to `main` the same day.
> **AG's mobile audit shipped as two promotes** (10-04, 10-05), once a
> GrantSpider mirror drift that blocked the first one was synced. **GS's
> sectioned deep-pass profile (GS#2978) went from schema to a community-foundation
> drain in a week.** The laptop crawl of the verified-grantmaker cohort
> finished, and the Council on Foundations directory became GS data. OverSteward
> itself merged only two PRs; most of its week was spent in the other repos.

### Shipped (2026-09-30 → 10-06)

- **OverSteward.**
  - The `aigranthelper-dev` card assembles review input against `staging`,
    and every AG UI change carries the mobile-excellent acceptance, a
    Nathan-law of 10-02 (#550, OS#547, OS#548;
    `shared/references/mobile-excellence.md`).
  - The review assembler reports a gaudi run that skipped unparseable files
    as UNMEASURED, and runs the reviewed repo's gaudi (#554, OS#552).
- **AG outage fix (AG#2306 → #2309, hotfixed to `main` as #2312, 10-04).**
  - The home page writes the corpus counts only when they change.
  - The giving fragments use the per-replica file cache, and a guard test
    requires `using=` on every cache tag.
  - The degraded fallback resets a broken connection instead of failing
    again with "another command is already in progress".
- **AG promotes #2310 (10-04) and #2343 (10-05).**
  - #2310 waited on AG#2311 (#2316), which synced AG's profile mirrors to
    GS `main`'s `foundation_facts_v`. Only `ci-heavy` saw the drift.
  - Together they carried about twenty mobile PRs: a phone nav, 24/44 px tap
    targets, a 12 px text floor, WCAG AA contrast and self-hosted fonts.
    Lighthouse mobile now reads 97 on `/data/` and 96 on a foundation page.
  - `/gov-programs/` went from 242,000 px to an agency index with 142
    per-agency hubs (#2337).
  - A mobile-matrix CI job was added (#2272, #2274).
  - `/gov*` is edge-cached: #2322 with the rule applied 10-05 (#2346); all
    four probed page types return `HIT`.
  - On 10-06, #2354 and #2357 closed AG#2328 and AG#2333.
- **AG enriched pages indexable (AG#2321 → #2323, hotfixed as #2329, 10-05).**
  Under Nathan's 10-04 ruling, a sectioned profile counts as enriched.
  AG#2324 (readers outside the gate) stays open.
- **AG build tokens (10-04/05).** The dead `WPHELPER_INSTALLATION_TOKEN`
  failed nine production cron deploys; the web service survived only on a
  cached layer. It was replaced on all 13 services (TD65, closed on a fresh
  wphelper clone). A follow-on mix-up in the CI secret broke PR installs for
  about 2.5 hours until the build token replaced it.
- **GS deep pass (GS#2978) and page selection (GS#2920, closed).**
  - The sectioned-profile schema and writer, then `foundation_facts` with
    page-quote and IRS provenance (migration `3dcdc697a021`).
  - The hybrid research drain, and a community-foundation cohort.
  - Nav-link discovery, second-hop discovery and facet pins.
  - Nine promotes (#2984 → #3074), followed by enrich-drain hardening:
    slice isolation (#3084), the re-pull fix (#3097, GS#3092), and one Bash
    prefix with a bound on every step (#3110, #3113, GS#3089).
  - #3118 (promoted in #3119) stops a disposition story from retiring the
    generation its own request wrote (GS#3107). Its repair is TD73.
- **GS crawl cohort finished.** After a WSL crash, the laptop crawl resumed
  for pass 3 (10-04) and pass 4 (10-05), with nothing cut. Then 633
  verified COF community foundations were crawled, and 618 now have the 3
  usable pages the drain needs.
- **COF directory as GS data (GS#3101 → #3105, #3109, #3111; promote #3114,
  migration `5d6a20445170`).** The `--apply` is held (see the watch-list).

### Corrections to the §3.15 watch-list

| §3.15 row | Correction as of 2026-10-06 |
|---|---|
| Government lane in the matchmaker AG#945 | still open; the 09-30 slot passed with no transcript showing the rescope |
| Duplicate canonicals AG#2228 | open; carried |
| Hub rankings carry closed funders GS#2940 | open; carried |
| Indexation read aborts on one GSC 500 AG#2224 | open; carried |
| `blocklist list` GS#2939 | open; carried |
| `db scratch` typos reach Sentry AG#1743, GS#2166, GS#2345 | all open; carried |
| Find-website residue from 09-28 | not re-verified this pass; carried |
| Find-and-confirm on the 53k, TD61 | TD61 still open, past its 09-30 due date |
| GitHub Actions billing, TD60 | **TD60 no longer open**. The 10-05 promote stall was GitHub's own Actions incident, not billing; dropped |
| `workflow_registry.md` describes the retired quote gate | not verified; carried |
| Review tooling PR C, OS#534 | open; carried |
| `grantmaker_status` batching GS#2764 | **still open**; two weeks undispatched |
| Dagster GS#2765, GS#2766/TD46, GS#2941 | all open; TD46 is still in Todoist |
| Keep-current GS#2398 → #2759 → #2760 | all open |
| Form 990 facsimile GS#2763 | open |
| Foundation media tracking | not raised; carried |
| Meta corporate giving GS#2767 | open |
| Test fixtures in production GS#2722 | open |
| AG feedback-triage design | not raised; carried |
| AG residue AG#2127–#2145 → GS#2761, #2762 | all nine open |
| AG#2134 `sub_` guard | open |
| Matchmaker re-weighting AG#2138 | open |
| Thankathon, OS#525 | OS#525 open; TD45 and TD53 still open |
| exchequer lacks the doctor | not verified; carried |
| Steward probe challenged OS#526 | open. TD68 (10-05) rotates `STEWARD_PROBE_TOKEN`, which a measurement harness leaked to B2 through a redirect |
| AG#2012 probes | open |
| Operator steps | TD3, TD6, TD11, TD20, TD25, TD38, TD45, TD46, TD53, TD56 and TD61 still open; **TD51 and TD60 closed**. TD62–TD64, TD66–TD70, TD72 and TD73 were added, and TD65 was added and closed |
| `verification_records` row count | not re-measured; carried |
| Grants re-ingest GS#2630 | open |
| Board connections | still gated on GS#1673 (open) |
| Google Ads sunset ai-assistants#10 | open; TD20 overdue |
| GS#2452 section 2 residue | #2452, #2464, #2466 open |
| GS#2465 / GS#2468 post-merge steps | GS#2468 is closed; the corpus refresh is still unrecorded |
| AG home-page A/B conversion read | still none. TD66 (10-05) asks Nathan to end the price experiment so `/` can be edge-cached |
| Dispatch agents → reviewer OS#459, #460 | open |
| Review-loop residue OS#454, #467, #468, #470, #544 | all open. **OS#454 may be answered by #554**, which runs the reviewed repo's gaudi; it needs checking against #554 and closing |
| `guard_main_worktree` blind to `git -C` | still unfiled |

### Started, not yet landed (October 6 watch-list)

| Item | Where | State |
|---|---|---|
| Reviewer scratch copies orphan bench DBs | OS#553 | branch `fix/issue-553-reviewer-scratch-db` pushed; its round-1 review returned PASS-WITH-FINDINGS (three findings). **No PR is open** |
| Reviewer worktrees outside `.claude/worktrees/` share a DB | OS#555, #546 | open |
| Dispatch playbook's `--auto` is an instant merge with no required checks | OS#551 | open; it recurred on AG#2323 |
| Assembler takes one `--issue` | OS#549 | open |
| COF directory `--apply` | GS#3101 follow-on | held on Nathan's scope ruling (every COF-listed grantmaker, or only community foundations) and on an importer fix for 3 dead and 7 alias directory URLs; unfiled |
| COF contact PII stored | GS#3106 | 510 prod rows; open |
| `migrate-prod` refused by its own boot guard | GS#3116 | open; the `GRANTSPIDER_SKIP_MIGRATION_CHECK=1` workaround stands |
| Crawl plan read outlives `transaction_timeout` | GS#3069 | open |
| Indexability readers outside the gate | AG#2324 | open |
| Home-page A/B Worker | AG#2353, TD70 | open |
| AG follow-ons from the mobile and edge pass | AG#2318 (cold-staging smoke), #2336 (CLS on slow 4G), #2302, #2349 (`/data/` 18 s), #2350 (noindex in the sitemap), #2351 (home TBT), #2251 home half (TD66) | open |
| Uptime monitors to `/healthz`, PetalBot block | TD63, TD64 | the classifier refused both from the session; they are Nathan's |
| `GS_Installation_Token` expiry | AG Railway `GH_INSTALLATION_TOKEN` | expires 2026-11-12; there is no expiry check (unfiled) |
| §3.15 carried rows | see the table above | every row marked open or carried |

**Unfiled intent seen in this pass's transcripts (flagged, not filed):**

- the drain stops cleanly before the 1,000-call cap (only a comment on the
  closed GS#3089);
- the Kearney write-up gap (28 facts verified, no history written);
- the wave 1a notification-date refresh after #3072, and wave 1b's 426
  refreshes;
- the leftover active `profile_attempt` row after a successful apply;
- `geography_text` missing from the American-spelling exceptions;
- a fetch path for the 121–136 bot-blocking community-foundation sites;
- a hook refusing `pkill -f` by pattern (third recurrence);
- a Railway build-token expiry check.

---

## §3.17 Mid-October 2026 — AG's billing moves to the current Stripe API, the WSL machine gets a real backup, and the IRS catch-up finds five bugs (reconciled 2026-10-13)

> Eleventh dream-produced pass. It covers the 10-12 cycle's 17 transcripts
> and the 10-13 cycle's 7 (four of them adversarial-reviewer verdicts or
> earlier dream runs). Three through-lines. **AG's billing stack was upgraded
> rather than replaced.** Nathan pushed back on swapping dj-stripe for
> in-house code, so the lane upgraded to stripe 15.6.1 and dj-stripe 2.11.0,
> pinned to `2026-08-26.dahlia`. Promote #2436 (10-12) carried that, annual Pro
> and Gift a year, with gift sales held. **OverSteward spent its
> week on its own machine.** The WSL backup became a readiness-gated monthly
> export plus a daily, self-verifying restic backup of `/home`. The estate's
> deployed copies in this repo became symlinks, and post-merge cleanup became
> one command. **GrantSpider's IRS data was brought current by hand on 10-12.**
> That run filed five bugs, including two that had been silent: the annual
> summary data has never loaded, and a resumed facsimile drain never renders
> new filings.

### Shipped (2026-10-06 → 10-13)

- **OverSteward.**
  - Reviewer scratch copies no longer leave bench databases that no session
    can attribute, and post-merge cleanup reaps the `.review` sibling (#557,
    #558, OS#553). GS (#3129) and Fiscus (#131) took the matching
    `worktree_db.py` refusal.
  - PR workflow doctrine: one full `make verify` per PR, with a lite gate and
    a diff ceiling before round 1 (#565, OS#563). The sequence was extended
    to the wphelper, ai-assistants, fiscus and exchequer cards (#570,
    OS#566). A sanctioned delta round now covers a commit that the post-review
    gate forces after a passing verdict (#568, OS#564).
  - `worktree_doctor.py cleanup-merged`: dispatch §5 as one allow-listable
    command (#575, OS#571). Deployment to the six dispatch-target repos is
    OS#572.
  - OverSteward's own deployed copies are relative symlinks into `shared/`,
    and the §12 caps count a proven pair once (#577, #579, OS#576).
  - WSL backup:
    - readiness gate (#585) and readiness-gated monthly export (#586),
      OS#581;
    - the export runs past idle Claude sessions, retries nightly when due,
      and alerts when overdue (#588, OS#587);
    - daily restic backup of `/home` with a self-verifying restore (#590,
      OS#582).
    The host install is TD81, and the key copy is TD82. Both are open, so the
    timer is not yet proven running.
- **AG billing and pricing.**
  - LAUNCH1 is redeemable on Builder monthly (hotfixes #2397, #2400,
    AG#2394). Promo codes are refused only on yearly prices.
  - Each plan's monthly application allowance is shown on `/pricing/` (#2408,
    AG#2395). The Responsible AI statement and the footer AI-disclosure line
    follow Nathan's 10-09 ruling (#2407, AG#2402).
  - Annual Pro engine and storefront (#2388, #2390).
  - Gift a year, AG#2271: G1 models (#2398), G2 purchase (#2410) and G3a claim
    link (#2421). Gift sales are held pending the TD80 test purchase (#2434).
  - The Stripe upgrade, AG#2424:
    - dahlia webhook payloads (#2426);
    - pinned API version (#2427);
    - shape-tolerant reads (#2429);
    - stripe 15.6.1 with dj-stripe 2.11.0 (#2431);
    - a nightly Stripe shape smoke (#2435).
- **AG promotes #2384 (10-08) and #2436 (10-12).**
  - #2384: the index-decline sitemap and canonical fixes (#2372, #2373), the
    `/_home/` arms and the edge Worker for the home-page A/B (#2377–#2383),
    and `warm_edge_cache` (#2376).
  - The #1853 indexation experiment was retired as concluded (#2375).
  - #2436, by its title: the Stripe 15 / dj-stripe 2.11 upgrade, annual Pro,
    Gift a year with sales held, and the hub links and speed work.
  - Hotfix #2416 (smoke under pytest-playwright 0.10). The state hubs' member
    lists are stored offline (#2420), and hubs link their indexable members
    (#2413).
  - AG#2423, a bench FK left by the drift stage, closed through #2442 after
    two PASS rounds.
- **GS section pass and about pass.**
  - Section-pass Workflow (#3136 → #3144–#3148). History went to v2 and then
    v3 (#3156, #3161, #3166).
  - The about-page research pass, seven PRs (#3170 → #3171–#3178), with
    facts-append provenance (migration in #3173) and claim dedup (#3196,
    #3199).
  - Crawl TLS handshake fix (#3189). The 55 directory hosts are denied
    (#3185, GS#2796). The dotenv walk-up was fixed (#3179, GS#2968).
  - `direct_giving_reports` (#3200, GS#1057 1/3); incremental
    `populate-people` (#3198, GS#984).
  - `db migrate-prod` boots through a behind schema (#3208, GS#3207).
  - Promotes: #3133, #3151, #3158, #3163, #3168, #3181, #3191, #3201, #3204
    and #3210.
- **GS IRS keep-current, run by hand on 10-12.**
  - 2 new 2026 TEOS archives and a fresh 2026 index were fetched.
  - 7,200 filers were seeded (to 310,058).
  - 13,254 foundations advanced, and 190,387 grant lines were loaded with 0
    errors.
  - The full 990-PF facsimile pass restarted from segment 0 at 8 workers
    (about 1,330 PDFs an hour). Nathan approved the worker change.
- **Sentry (10-12).** PYTHON-2S was filed as GS#3213, a weekly backup reaped
  while `pg_dump` was still running. AIGRANTHELPER-3C was added to AG#2224.

### Corrections to the §3.16 watch-list

| §3.16 row | Correction as of 2026-10-13 |
|---|---|
| Reviewer scratch copies orphan bench DBs, OS#553 | **closed**: #557 and #558 merged |
| Reviewer worktrees outside `.claude/worktrees/`, OS#555, #546 | both open |
| Dispatch `--auto` instant merge, OS#551 | open. AG workers now wait for ci-light and smoke-guards and then merge with `--match-head-commit`, but that is practice, not the playbook |
| Assembler takes one `--issue`, OS#549 | open |
| COF directory `--apply`, GS#3101 | GS#3101 **closed** 10-06 and #3130 skips dead or alias directory URLs. Whether the `--apply` ran is not verified in any transcript; carried |
| COF contact PII, GS#3106 | **closed**: #3131 dropped the contact columns (promote #3133) |
| `migrate-prod` refused by its boot guard, GS#3116 | #3208 (GS#3207) lets it boot through a behind schema. GS#3116 is still open; check it against #3208 and close it |
| Crawl plan read outlives `transaction_timeout`, GS#3069 | open |
| Indexability readers outside the gate, AG#2324 | open |
| Home-page A/B Worker, AG#2353, TD70 | the Worker code shipped (#2381–#2383, promote #2384). AG#2353 and TD70 (Workers token) are still open, so it is not deployed |
| AG mobile/edge follow-ons #2318, #2336, #2302, #2349, #2350, #2351, #2251 | all open |
| Uptime monitors, PetalBot, TD63, TD64 | both open |
| `GH_INSTALLATION_TOKEN` expiry 2026-11-12 | still no expiry check and still unfiled. The 10-12 cycle rotated AG's `BUMP_PR_TOKEN`; an expired one makes no workflow fail and quietly opens bump PRs that get no CI |
| Government lane AG#945, canonicals AG#2228, GSC 500 AG#2224, AG#2012 | all open. #2373 made hub canonicals query-free (promote #2384); AG#2228 needs checking against it and closing |
| GS#2940, #2939, #2764, #2765, #2766/TD46, #2941, #2767, #2722, #2630 | all open |
| `db scratch` typos reach Sentry, AG#1743, GS#2166, GS#2345 | all open. It recurred on 10-12: a mistyped read-only query raised a GS Sentry event |
| Keep-current GS#2398 → #2759 → #2760 | all open. The 10-12 hand run shows why #2759 must be built: see GS#3214–#3219 below |
| Form 990 facsimile GS#2763 | open; no plain 990 renders exist |
| AG residue (nine open: AG#2127, #2132, #2133, #2134, #2137, #2138, #2140, #2141, #2145) → GS#2761, #2762 | all open |
| Thankathon OS#525 | open. TD45 is no longer open; TD53 is still open, and TD78 (Railway database switch and cron) was added |
| Steward probe challenged, OS#526; TD68 | both open |
| Board connections, GS#1673 | open |
| Google Ads, ai-assistants#10; TD11, TD20 | all open; TD20 is two weeks overdue |
| GS#2452 section 2, #2464, #2466 | all open |
| Dispatch agents → reviewer, OS#459, #460 | open |
| Review-loop residue OS#454, #467, #468, #470, #544 | all open. OS#454 is still unchecked against #554 |
| Review tooling PR C, OS#534 | open |
| Operator steps | still open: TD3, TD6, TD11, TD20, TD25, TD38, TD46, TD53, TD56, TD61, TD62, TD63, TD64, TD67, TD68, TD69 and TD70. **No longer open: TD45, TD66, TD72 and TD73.** Added: TD74 and TD76–TD82, all open. past due: TD3, TD20, TD46, TD61, TD76, TD77 and TD80 |
| AG home-page A/B conversion read | the #1853 indexation experiment is concluded (#2375). No conversion read of the price arms appears in any transcript |
| `guard_main_worktree` blind to `git -C` | still unfiled |
| GS#2465 / GS#2468 post-merge steps | GS#2468 closed; the corpus refresh is still unrecorded; carried |
| Find-and-confirm on the 53k, TD61 | TD61 still open, two weeks past its 09-30 due date |
| GitHub Actions billing TD60; TD51, TD65 | already closed by 10-06; dropped. The dispatch `--auto` recurrence on AG#2323 is folded into the OS#551 row |
| Find-website residue, `workflow_registry.md`, media tracking, feedback-triage design, exchequer doctor, `verification_records` count | not raised this pass; carried |

### Started, not yet landed (October 13 watch-list)

| Item | Where | State |
|---|---|---|
| IRS keep-current fixes | GS#3215 (annual summary `--download` crashes; no SOI extract has ever loaded, so `filings` is 136,465 behind), GS#3218 (a resumed drain never reaches new filings), GS#3219 (`fetch_xml` re-reads each archive's central directory; the drain is parent-bound) | Nathan deferred these to **Wed 10-14**: dispatch the three, then re-run the annual summary ingest for the orgs updated on 10-12 |
| Stale current-year index, negative FMV/giving | GS#3214, GS#3217 (24 foundations stuck) | open |
| Full 990-PF facsimile pass | about 40,000 renderable filings at about 1,330 an hour | still running on 10-13 at 03:42, and the laptop must stay awake. About 2,850 filings from 2018–19 have no form map, and about 260 lack public XML |
| GS weekly backup reaped mid-dump; `ag_tenant` dump fails weekly | GS#3213, GS#2551 (same class); GS#2128 (drop the dead AG tenant pointer) | open |
| Gift a year G3b and G4, gift sales | AG#2271, TD80 | sales are held on the TD80 test purchase, which was due 10-12 |
| Consultant firm-wide allowance; app top-up pack; trial allowance | AG#2414, AG#2396, AG#2288 | open. App limits are advertised but not enforced in production |
| Stripe upgrade epic | AG#2424 | open after #2431 and #2435 |
| WSL backup PR 3 of 3, and its runbook | OS#583, OS#589 | open. TD81 and TD82 must land before the timer counts as live |
| `.claude/tmp` scratchpad janitor (42 GB of C: pressure) | OS#584 | open |
| Cleanup verb rollout; stack cleanup | OS#572, OS#573 | open |
| Review tooling gaps from the AG billing lane | OS#574 (delta round refused after PASS-WITH-FINDINGS), OS#580 (`pkill -f` in dev cards), OS#591 (the AG lite gate misses SMELL-003) | open |
| OS#576 follow-ups | OS#578 | open |
| §3.16 carried rows | see the table above | every row marked open or carried |

**Unfiled intent seen in this pass's transcripts (flagged, not filed):**

- dream `finalize` still leaves the regenerated `MEMORY_FULL.md` (and any
  hand-written memories) uncommitted. That is now 15 runs in a row, and the
  10-12 run offered to file the fix. OS#501 covers only the over-budget half;
- a `GH_INSTALLATION_TOKEN` and `BUMP_PR_TOKEN` expiry check (carried);
- a `--since-date` or per-org mode for `ingest-annual-extracts`, so a
  catch-up can target the orgs one run updated (today only a full run
  covers them).

---

## §3.18 Late October 2026 — AG braces for a signup surge, GS stops holding Neon open, and the backup goes live (reconciled 2026-10-20)

> Twelfth dream-produced pass. It covers the 10-20 cycle's 11 transcripts.
> Five were earlier dream runs, Sentry sweeps or adversarial-reviewer verdicts;
> the rest were AG sessions plus one-off research questions. Three
> through-lines. **AG was built for a surge.** Nathan's 10-16 rulings for the
> FBNYC coupon scenario (AG#2467) produced bounded outbound calls, threaded
> gunicorn with pooled tenant connections, a durable mail outbox, cohort
> admission behind Turnstile, and a load-test harness. Promote #2477 (10-17)
> carried the first half. **GrantSpider's drains stopped holding Neon active.**
> The enrich drain became a claim-queue hub (GS#3239), and the funding-profile
> and synopsis drains moved to segment drains: they pull a manifest, do the
> work with Neon idle, and write back in batches (GS#3271, #3272), as Nathan's
> GS#2384 ruling requires. **OverSteward's WSL backup is live.** The sixth
> session-start sweep and the logon canary shipped, and TD81 and TD82 closed.

### Shipped (2026-10-13 → 10-20)

- **OverSteward.**
  - Backup health as the sixth session-start sweep, with a mirrored restic
    marker (#594). The logon canary reads backup age, and the runbook gained
    Path C via restic (#595, OS#583). The runbook names the live restic
    backup (#593, OS#589). The host install (TD81) and the key copy (TD82)
    are closed, so the timer counts as live.
  - The `.claude/tmp` scratchpad janitor (#601, OS#584). The first attempt,
    #598, closed unmerged, and the janitor now skips any session directory
    that holds a git repository. Round-3 holes OS#596 and OS#597 are closed.
  - The `enrich-worker` agent card, a lean Sonnet worker for the GS
    enrich-drain claim queue (#600, OS#599). Its completeness rule says never
    shorten a list (#604, OS#603).
- **AG signup surge, AG#2467.**
  - Every request-path outbound call is bounded under gunicorn's 60 s
    (#2468).
  - T1: threaded gunicorn, pooled tenant connections and a DB capacity row
    (#2470).
  - T2: a durable mail outbox, where every mail is a row first (#2471).
  - T3: cohort admission for a 2,000-seat launch (#2476), and Cloudflare
    Turnstile on signup and `/beta/` (#2480). The Turnstile token is TD85.
  - T4: load-test settings and endpoints (#2482), and a locust scenario,
    evaluator and Railway recipe (#2487). #2487 merged before its CI
    finished; the checks have since finished green (11 success, 1 skipped).
  - Test settings pin `STRIPE_PRICE_*`, so the primary `.env` can no longer
    change rendered pricing (#2472).
- **AG billing disclosure and board.**
  - LAUNCH1 (once-coupon) subscribers get the T-7, T-1 and T-0 emails, and a
    cancelled free month gets none (#2463, AG#2459). The card and the
    follow-up charge are disclosed after a free month (#2465, AG#2439), and
    on the home-page promo note (#2462, AG#2460).
  - Click a board date to change it in place (#2456, AG#2446). Twin rows
    written before it remain in the data (AG#2475).
  - Mobile: the signed-in workspace fits a phone (#2455, AG#2443), and the
    signup honeypot is clipped (#2449, AG#2448). The work now has an epic,
    AG#2486.
  - A naive ProPublica lastmod is read as UTC (#2445, AG#2444).
- **AG promote #2477 (10-17).** Its commits carry #2468 and #2470–#2472
  (threaded gunicorn with the pooled DB, the email outbox, the pricing pin),
  board date editing (#2456), the billing disclosure (#2459–#2465) and the
  mobile fixes; its title adds the help-centre reconcile (#2474). Back-merge
  #2479. Cohort admission (#2476),
  Turnstile (#2480) and the T4 harness (#2482, #2487) are on staging only.
- **GS IRS keep-current fixes**, which closed the 10-13 watch-list rows:
  - archive handle reuse (#3220, GS#3219; promote #3221);
  - refusal rows, a pull-missing drain and a plan lock for the facsimile
    drain (#3225, #3228, #3229, GS#2398; promote #3230). GS#3218 closed with
    them;
  - the SOI annual extract download streams through the shared downloader
    (#3234, GS#3215; promote #3235);
  - the archive year is resolved from every cached index year, and a refusal
    class is re-admitted (#3274, GS#3242; promote #3277).
- **GS enrich drain, GS#3239.**
  - The drain-cost meter (#3240) and model and cache pricing (#3251).
  - The claim queue (#3245) and the claim-queue hub (#3249). The slice drain
    was removed (#3260, #3261).
  - The proving-run kit (#3252); quality parity and the completeness rule
    (#3256); the hub cap (#3263); and one extract per funder per run
    (#3266).
  - Promotes: #3246, #3253, #3257 and #3268.
- **GS segment drains.** The funding-profile scope verb, chunked pull and
  chunked write-back (#3282, #3283, #3285, GS#3271). The synopsis segment
  drain (#3287, #3288, GS#3272). Funding profiles no longer trip the style
  gate on recipient data (#3276, GS#2530). Promote #3289 (10-17), back-merge
  #3291.
- **GS other.** A registry-reconciling prune for corporate-direct rows (#3250,
  GS#3244). funding_profile chooses a or an by sound (#3243, GS#3241). The
  weekly bandit audit (#3227).
- **Sentry (10-19).** AIGRANTHELPER-3G was filed as AG#2481: the weekly
  `monitor_indexation` sweep hit the 15 s statement timeout in
  `_largest_giving_by_foundation`. PYTHON-2W was filed as GS#3293:
  `grants_gov_daily_job` was reaped as a zombie, the fifth job hit that way.
  PYTHON-2V and PYTHON-2X were filed as GS#3294: a malformed worker
  `results.json` crashes `enrich-profile`. PYTHON-2Y and PYTHON-2Z were
  resolved as noise.

### Corrections to the §3.17 watch-list

| §3.17 row | Correction as of 2026-10-20 |
|---|---|
| IRS keep-current fixes GS#3215, #3218, #3219 | **all closed**: #3220, #3229 and #3234, promoted. The re-run of the annual summary ingest for the orgs updated on 10-12 does not appear in any transcript; carried |
| Stale current-year index GS#3214; negative FMV GS#3217 | both open |
| Full 990-PF facsimile pass | its drain was rebuilt (GS#2398, GS#3242). Whether the 10-13 pass finished is not in any transcript; carried |
| Weekly backup reaped GS#3213, GS#2551; GS#2128 | all open. GS#3293 now names a fifth reaped job and asks whether to fix it once in the reaper |
| Gift a year G3b/G4, TD80 | AG#2271 and TD80 both still open. TD80 is eight days past due |
| Consultant allowance, top-up pack, trial allowance AG#2414, #2396, #2288 | all open |
| Stripe upgrade epic AG#2424 | open |
| WSL backup PR 3 of 3, runbook OS#583, #589 | **closed** (#593, #594, #595). TD81 and TD82 closed |
| Scratchpad janitor OS#584 | **closed** (#601). Mid-exec blind reads are filed as OS#602 |
| Cleanup verb rollout and stack cleanup OS#572, #573 | open |
| Review tooling gaps OS#574, #580, #591 | all open. OS#606 (the AG card's lite gate loads the primary `.env`) and OS#607 (the orchestrator polls inline) were added |
| OS#576 follow-ups OS#578 | open |
| Reviewer worktrees and DBs OS#555, #546; dispatch `--auto` OS#551; one `--issue` OS#549 | all open |
| `migrate-prod` boot guard GS#3116 vs #3208 (GS#3207) | GS#3116 still open and still unchecked against #3208 |
| Crawl plan read GS#3069; indexability readers AG#2324 | both open |
| Home-page A/B Worker AG#2353, TD70 (code in #2381–#2383) | both open; not deployed |
| AG mobile/edge follow-ons #2318, #2336, #2302, #2349, #2350, #2351, #2251 | all open. The new epic AG#2486 should parent them |
| Government lane AG#945, canonicals AG#2228 vs #2373, GSC 500 AG#2224, AG#2012 | all open. AG#2228 is still unchecked against #2373 |
| GS#2940, #2939, #2764, #2765, #2766/TD46, #2941, #2767, #2722, #2630 | all open |
| `db scratch` typos reach Sentry AG#1743, GS#2166, GS#2345 | all open |
| Keep-current GS#2759 → #2760; Form 990 facsimile GS#2763 | all open (GS#2398 closed, above) |
| AG residue AG#2127, #2132, #2133, #2134, #2137, #2138, #2140, #2141, #2145 → GS#2761, #2762 | all open |
| Thankathon OS#525, TD53, TD78; steward probe OS#526, TD68 | all open |
| Board connections GS#1673; Google Ads ai-assistants#10, TD11, TD20 | all open; TD20 is three weeks overdue |
| GS#2452 section 2, #2464, #2466 | all open |
| Dispatch agents → reviewer OS#459, #460; review tooling PR C OS#534 | all open |
| Review-loop residue OS#454, #467, #468, #470, #544 | all open. OS#454 is still unchecked against #554 |
| Rows §3.17 already closed or dropped (OS#553 via #557/#558; GS#3101/#3130, GS#3106/#3131 in promote #3133; GS#2468; the #1853 experiment via #2375; the AG#2424 sub-PRs #2431, #2435; the dispatch `--auto` recurrence on AG#2323; TD45, TD51, TD60, TD65, TD66, TD72, TD73) | dropped |
| COF directory `--apply`, the GS#2465 corpus refresh, the home-page A/B conversion read, `guard_main_worktree` blind to `git -C`, TD61 find-and-confirm | not raised this pass; carried |
| Operator steps | still open: TD3, TD6, TD11, TD20, TD25, TD38, TD46, TD53, TD56, TD61, TD62, TD63, TD64, TD67, TD68, TD69, TD70, TD74, TD76, TD77, TD78 and TD80. **No longer open: TD79, TD81 and TD82.** Added: TD85, open |
| `GH_INSTALLATION_TOKEN` expiry 2026-11-12 | still unfiled, and now 23 days out |

### Started, not yet landed (October 20 watch-list)

| Item | Where | State |
|---|---|---|
| Signup surge T5 and promote | AG#2467 | T1–T4 are merged to staging, and T1/T2 are in production (#2477). T5 is next: the restore drill, the preflight script, sent-outbox pruning and a cohort-lock concurrency test. The loadtest environment (about $0.30 a session) needs Nathan's OK before it is provisioned |
| Post-promote checks | AG#2467 | still owed: the tenant connection headroom row, and web memory with 3 workers each loading MiniLM |
| Turnstile on production | AG#2480, TD85 | the token needs Turnstile Edit permission, which no existing token has |
| Plain-English foundation search | AG#2457 | planned, not built. The LLM translates a question into SearchParams and never runs a query |
| Test DB allow-list guard | AG#2473 | open; queued after T5 |
| Board reminder twins | AG#2475 | open. The row count is unverified, and cleanup is dry-run first |
| Indexation sweep timeout | AG#2481 | open |
| Mobile-excellence epic | AG#2486 | open, 11 sub-issues |
| Zombie reaper, fifth job | GS#3293 | open |
| Malformed worker `results.json` | GS#3294 | open |
| Janitor mid-exec blind read | OS#602 | open |
| Dispatch skill text says the opposite of the harness about `run_in_background` | OS#605 | open |
| §3.17 carried rows | see the table above | every row marked open or carried |

**Unfiled intent seen in this pass's transcripts (flagged, not filed):**

- the `pgrep -f` self-match. A dispatch agent's wait loop, `until ! pgrep -f
  "run-local.sh gaudi"`, matched its own shell and ran for 27 hours, and it
  blocked the WSL full export twice on 10-19. The 10-19 session meant to file
  it as a kaizen item on Monday, and no issue exists. OS#559 and OS#580 cover
  `pkill -f`, not this;
- the #2487 trajectory note is named PR2483 and needs a docs fix;
- dream `finalize` still leaves the regenerated `MEMORY_FULL.md` (and any
  memories a session hand-wrote) uncommitted. That is now 16 runs in a row
  (carried);
- a `GH_INSTALLATION_TOKEN` and `BUMP_PR_TOKEN` expiry check (carried);
- a `--since-date` or per-org mode for `ingest-annual-extracts` (carried).

---

## §3.19 October 22 2026 — Railway is breached, GS maps sub-state pass-through money, and OverSteward starts carrying Nathan's follow-through (reconciled 2026-10-22)

> Thirteenth dream-produced pass. §3.18 was drafted on 10-20 but never
> committed: its run stopped at the Docker-gated commit hook, and it ships in
> the same PR as this section. This pass covers 54 transcripts. Forty-six were
> adversarial-reviewer verdicts, earlier dream runs, or one-line sessions; the
> rest were working sessions. Three through-lines. **Railway disclosed a breach
> of customer environment variables on 10-21.** The rotation of every Railway
> secret is TD89, which is still open. On 10-22 Railway invalidated every
> platform API token, which killed Exchequer's billing connector and GS's
> daemon-watchdog until new tokens are minted (TD90). Two of AG's three
> database backup lanes failed in the rotation, which left only Railway's own
> volume snapshot live. **GrantSpider began mapping sub-state pass-through
> funding** (GS#3295): the authority schema, the GA and SC census seeds, a
> Federal Audit Clearinghouse connector, and USASpending subawards into funds
> edges. **OverSteward began carrying Nathan's follow-through for him.** The
> nightly Estate Brief writes to his vault, abandoned work is shelved by a
> sweep, and the intake splits `tribe` from `agent-finding`. The status docs
> nobody maintained are retired.

### Shipped (2026-10-20 → 10-22)

- **OverSteward.**
  - The nightly Estate Brief in the vault: a shipped ledger plus one ask
    (#616, OS#611). A later change adds work shelved overnight, the ask's
    actual question, and known failures (#619, OS#612).
  - The abandoned-work sweep, dry-run by default (#618, OS#612 part 1).
  - The intake split: `tribe` and `agent-finding` labels, a tribe-first queue,
    and a backfill classifier (#617, OS#613). Nathan's own ideas go to the
    Estate Idea Incubator note in his vault, not to GitHub.
  - `Stewards_Ledger.md` and `MASTER_TODO.md` are retired (#615, OS#614).
  - `new-session.sh` leaves a tracked `.envrc` alone and prints its exports
    instead (#610, OS#608).
- **AG (staging only).** There has been no promote since #2477 (10-17).
  Railway's GitHub trigger stopped deploying staging after 10-20, so the
  merges below are not yet on the staging service either (AG#2508).
  - Ops charts get a fixed-height parent and stop growing off the page (#2492,
    AG#2491).
  - Tailwind scans only shipped files, so prose can no longer mint utilities
    (#2496, AG#2495). An inline-CSS ratchet lets per-template counts only fall
    (#2497, #2499, #2500).
  - The Django admin is branded, with a Navy Night dark mode (#2494).
  - Billing: a warning before any charge that follows a discounted period
    (#2503, AG#2466). The billing docs and the promo disclosure now say what
    Stripe does (#2505, AG#2461). The Pro trial switch and return services
    (#2506) and the Stripe coupon tool (#2507) are both for AG#2458, which is
    still open.
- **GS funding-authority map, GS#3295 (all on staging).**
  - Schema: authorities, aliases, areas, channels, edges, sightings, and
    completeness tables with an attribution-floor ratchet (#3308–#3311,
    GS#3297).
  - State-funded programs are first-class (#3313, GS#3312). A program listed
    under two roles confers both (#3320, GS#3316).
  - GA and SC census seeds and `authorities load` (#3314, #3315, GS#3298).
  - A FAC single-audit connector, resumable ledger and `discover fac`
    (#3317, #3318, GS#3299).
  - USASpending all-ALN subawards into sightings (#3321). Name resolution,
    $250k auto-nodes and funds edges (#3324). Corrected runbook numbers
    (#3325). These close GS#3300.
  - GA regional commissions and SC COGs are seeded as host nodes (#3326,
    GS#3322).
  - Weekly bandit audit (#3307).

### Corrections to the §3.18 watch-list

| §3.18 row | Correction as of 2026-10-22 |
|---|---|
| Signup surge T5 and promote, AG#2467 | open. No AG promote since #2477 |
| Turnstile on production, AG#2480, TD85 | #2480 is merged to staging. TD85 is still open |
| Plain-English search AG#2457; test DB guard AG#2473; board twins AG#2475; indexation timeout AG#2481; mobile epic AG#2486 | all open |
| GS#3293 zombie reaper; GS#3294 malformed `results.json` | both open |
| OS#602 janitor blind read; OS#605 `run_in_background` text | both open |
| Unfiled intent: `pgrep -f` self-match, #2487 note misnamed, finalize residue, token-expiry check, per-org annual ingest | still unfiled. Finalize left residue again this run (17 in a row) |
| Operator steps | still open: TD3, TD6, TD11, TD20, TD25, TD38, TD46, TD53, TD56, TD61, TD62, TD63, TD64, TD67, TD68, TD69, TD70, TD74, TD76, TD77, TD78, TD80 and TD85. Added: TD89 and TD90, both open |
| Stale index GS#3214; negative FMV GS#3217; reaped jobs GS#3213, GS#2551, GS#2128 | all open; not raised this pass |
| AG billing AG#2271, #2288, #2396, #2414; Stripe epic AG#2424 | all open |
| Cleanup rollout OS#572, #573; review tooling OS#574, #580, #591, #606, #607; OS#578; reviewer DBs OS#555, #546; OS#551, #549 | all open |
| `migrate-prod` guard GS#3116 (vs #3208); crawl plan GS#3069; indexability AG#2324; A/B Worker AG#2353 | all open. GS#3116 is still unchecked against #3208 |
| AG mobile follow-ons AG#2318, #2336, #2302, #2349, #2350, #2351, #2251 | all open |
| Government lane AG#945, canonicals AG#2228, GSC 500 AG#2224, AG#2012 | all open. AG#2373, which AG#2228 was to be checked against, is closed; the check is still owed |
| GS#2940, #2939, #2764, #2765, #2766, #2941, #2767, #2722, #2630 | all open |
| `db scratch` typos AG#1743, GS#2166, GS#2345 | all open |
| Keep-current GS#2759, #2760; facsimile GS#2763 | all open |
| AG residue AG#2127, #2132, #2133, #2134, #2137, #2138, #2140, #2141, #2145; GS#2761, #2762 | all open |
| Thankathon OS#525; steward probe OS#526 | both open |
| Board connections GS#1673; Google Ads ai-assistants#10 | both open |
| GS#2452, #2464, #2466 | all open |
| OS#459, #460, #534; OS#454, #467, #468, #470, #544 | all open. OS#454 is still unchecked against #554 |

### Started, not yet landed (October 22 watch-list)

| Item | Where | State |
|---|---|---|
| Railway breach rotation | TD89 | open. AG's Postgres password has to be rotated through the dashboard's Regenerate button, not by setting a variable |
| Railway API tokens | TD90 | open. Exchequer's billing connector and GS's daemon-watchdog are dead until it is done |
| AG backup lanes | AG (PITR bucket, nightly B2 dump) | both failed with 403s after the key rotation, so Railway's volume snapshot is the only live backup. Not filed |
| AG staging not deploying | AG#2508 | open. A manual `--from-source` redeploy was correctly refused, because staging shares the production database |
| CI mobile matrix red | AG#2502 | open. Playwright cannot install Chromium on `ubuntu-latest` (26.04) |
| AG Pro trial | AG#2458 | open. Services and coupon tool merged to staging |
| Funding-authority map, rest of the epic | GS#3295; GS#3301–#3306, #3323 | open: completeness, tracker, views, email intake and the `subscribe` drain with its CRAWL_POLICY amendment |
| PyMuPDF still imported | GS#3296 | open, against the GS#2602 permissive-stack ruling |
| `is_tracked` reads exit 128 as untracked | OS#609 | open |

**Unfiled intent seen in this pass's transcripts (flagged, not filed):**

- the failure of AG's two self-managed backup lanes after the rotation;
- the Standing Orders layer is again within 24 bytes of its budget after this
  run's trims, so the next new Law will refuse finalize. OS#501 covers the
  missing procedure, not the headroom;
- the 10-08 lesson-promotion commit was never pushed. It ships in its own PR
  from this run;
- every §3.18 unfiled item (carried).

## §3.20 Late October 2026 — AG ships two promotes for consultants and trials, GS goes after website accuracy, and OverSteward rate-limits GS promotes (reconciled 2026-10-29)

> Fourteenth dream-produced pass. It covers 47 transcripts. Thirty-one were
> adversarial-reviewer verdicts or one-line sessions, and the rest were
> working sessions. Three through-lines. **AG ended its promote drought.**
> #2535 (10-26) and #2566 (10-28) shipped the Pro trial, multi-month passes,
> Turnstile cohort admission, the nonprofit-or-consultant signup fork, and
> deadline reminders for consultants. **GrantSpider turned from enrichment
> volume to website accuracy.** It held funders whose giving pages were
> uncrawled, crawled them before the run ended, then measured the website
> verifier against the drain's identity gate (GS#3407: the verifier passes
> 15–20% wrong sites). **OverSteward put a brake on GS promotes.** In October,
> 40 pushes to GS `main` each ran the roughly 103-minute neon-integration job,
> about 4,100 Actions minutes in all, even though the doctrine called for
> weekly promotes. Nathan approved a hook on 10-28. `guard_promote_cadence`
> now refuses a staging→main promote PR within six days of the last one
> unless the command carries a hotfix reason (#635, OS#634). GS also moved
> neon-integration to a weekly pre-promote run (#3411).

### Shipped (2026-10-22 → 10-29)

- **OverSteward.**
  - `guard_promote_cadence` (#635, OS#634).
  - `data/secrets_registry.yaml`, the per-copy secrets list, with the drifted
    database rows corrected and the tenant Postgres rotation procedure
    (#630). OS#629 stays open for the reconciliation sweep.
- **AG — promote #2535 (10-26).** The in-app Pro trial and the
  discounted-subscription plan switch close AG#2458 (#2511, #2517). Multi-month
  passes redeemed from `/pass/<CODE>/` close AG#2519 (#2520, #2521, #2523). A
  live signup trial draws Pro's application allowance, closing AG#2288 (#2531).
  Also in this promote: giving-radius cleanup (#2526, #2529), Typical Grant
  quartiles over every current grant (#2528), and the seven-day edge window on
  foundation profiles (#2534), which is AG#2356's origin half. The issue stays
  open. Cohort admission with Turnstile (#2480) went to production here.
- **AG — hotfix #2513 (10-23).** Builder advertises and enforces no
  application allowance.
- **AG — promote #2566 (10-28).** The nonprofit-or-consultant signup fork,
  with the consultant path's free month built in (#2561, AG#2550). Deadline
  reminders reach consultants who manage a client org (#2562, AG#2560). The
  help centre now has separate nonprofit and consultant walkthroughs (#2559),
  and the phone menu has Sign Out (#2564). Help-centre screenshot capture
  survives Turnstile and redacts every email (#2542, #2545–#2547, #2549), and
  the help centre is reconciled with the 10-26 promote (#2540). The CI mobile
  matrix pinned to ubuntu-24.04, which closed AG#2502 (#2510), went out
  earlier, in promote #2535.
- **AG (staging only, after #2566).** Consultants no longer see firm-billing
  links or checkout in a client org (#2571, #2584, #2586). A program created
  from the funder handoff now saves (#2587). The saved-funder page swaps in on
  save and unsave (#2588). The Programs page has search and sort (#2590,
  AG#2574).
- **GS — promotes #3348, #3355, #3361, #3366, #3379, #3386, #3400
  (10-24 → 10-28), plus hotfix #3391.**
  - Identity-gate mismatches are written back as verdicts, and finished drain
    journals are harvested for them (#3334, #3336, #3338). This closes GS#2636.
  - The GS#3337 enrichment-source fixes: 990 placeholder recipients are
    dropped and site evidence outranks the Part XV checkbox (#3339). A funder
    is held while its giving page is uncrawled (#3340). A giving facet lets
    crawl discovery reach a corporate parent's giving hub (#3342). Guideline
    PDFs are captured (#3346, #3347). GS#3337 stays open.
  - `crawl add-document` attaches an operator-named document (#3354).
  - `find-pull --deep-pass` for the websiteless and mismatch cohorts (#3360).
    `find-websites` searches three ways before returning a null (#3365) and
    never counts a refused search (#3374).
  - verify-apply requires per-row verbatim evidence (#3377).
  - Regional concentration beats national reach in the archetype (#3378).
  - enrich-drain crawls the funders a run held before the run ends (#3382,
    #3385, GS#3372, Nathan's ruling) and reserves those crawl passes out of
    its agent cap (#3399).
  - sqlalchemy is held below 2.1 so dagster-postgres stays on psycopg2
    (#3391). GS#3390, the Dagster outage behind it, is still open.
- **GS (staging only).**
  - Funding-authority completeness: county closure, pass-through dollar
    attribution, and FAC resubmission exclusion close GS#3301 (#3328, #3330).
    The opportunity tracker's date events, revisions, close_date mirror and
    closed verdict close GS#3302 (#3421, #3422).
  - Website accuracy, GS#3407: `dq verify-precision` (#3414, #3415, GS#3413),
    an `unsure` verdict routed to find-and-confirm (#3417, GS#3416), more
    evidence for the judge (#3419), and an identity gate that treats a
    funder's page on a host domain as its own (#3420). GS#3418 is closed.
  - Crawl counts distinct pages rather than link rows (#3406). The weekly
    neon-integration change is #3411 (GS#3408).
- **Thankathon (unregistered, OS#525).** The django-axes lockout keys on
  `X-Real-IP` (PR#62). The 09-24 fix used the rightmost X-Forwarded-For hop,
  and that hop turned out to be Railway's CDN edge. Mail goes through Resend on
  the root `goldenharvest.org` domain.

### Corrections to the §3.19 watch-list

| §3.19 row | Correction as of 2026-10-29 |
|---|---|
| Railway breach rotation, TD89; Railway API tokens, TD90 | both still open. TD93 (re-mint `GS_PROD_TOKEN` in the right project) and TD94 (Neon passwords) were added |
| AG backup lanes | not raised this pass; still unfiled |
| AG staging not deploying, AG#2508 | closed |
| CI mobile matrix red, AG#2502 | closed by #2510 |
| AG Pro trial, AG#2458 | closed; shipped in #2535 |
| Funding-authority map, GS#3295; GS#3301–#3306, #3323 | GS#3295 is open. GS#3301 and GS#3302 are closed on staging. GS#3303, #3304, #3305, #3306 and #3323 are open |
| PyMuPDF still imported, GS#3296 | open, against the GS#2602 permissive-stack ruling |
| `is_tracked` exit 128, OS#609 | open |
| Signup surge AG#2467; plain-English search AG#2457; test DB guard AG#2473; mobile epic AG#2486 | all open |
| Turnstile on production, TD85 | closed; Turnstile shipped in #2535 |
| GS#3293 zombie reaper; GS#3294 malformed `results.json`; OS#602; OS#605 | all open |
| Operator steps | closed since 10-22: TD6, TD25, TD38, TD53, TD78 and TD85. Still open: TD3, TD11, TD20, TD46, TD56, TD61, TD62, TD63, TD64, TD67, TD68, TD69, TD70, TD74, TD76, TD77, TD80, TD89 and TD90. Added and open: TD91 to TD96, TD98 and TD101 |
| Board twins AG#2475; indexation timeout AG#2481 | both open |
| Stale index GS#3214; negative FMV GS#3217; reaped jobs GS#3213, GS#2551, GS#2128 | all open |
| AG billing AG#2271, #2288, #2396, #2414; Stripe epic AG#2424 | AG#2288 is closed (#2531). The rest are open |
| Cleanup rollout OS#572, #573; review tooling OS#574, #580, #591, #606, #607; OS#578; reviewer DBs OS#555, #546; OS#551, #549 | all open |
| `migrate-prod` guard GS#3116 (vs #3208); crawl plan GS#3069; indexability AG#2324; A/B Worker AG#2353 | all open. GS#3208 is closed, and GS#3116 has still not been checked against it |
| AG mobile follow-ons AG#2318, #2336, #2302, #2349, #2350, #2351, #2251 | all open |
| Government lane AG#945, canonicals AG#2228, GSC 500 AG#2224, AG#2012 | all open. AG#2228 has still not been checked against the closed AG#2373 |
| GS#2940, #2939, #2764, #2765, #2766, #2941, #2767, #2722, #2630 | all open |
| `db scratch` typos AG#1743, GS#2166, GS#2345 | all open |
| Keep-current GS#2759, #2760; facsimile GS#2763 | all open |
| AG residue AG#2127, #2132, #2133, #2134, #2137, #2138, #2140, #2141, #2145; GS#2761, #2762 | all open |
| Thankathon OS#525; steward probe OS#526 | both open |
| Board connections GS#1673; Google Ads ai-assistants#10 | both open |
| GS#2452, #2464, #2466 | all open |
| OS#459, #460, #534; OS#454, #467, #468, #470, #544 | all open. OS#454 has still not been checked against #554 |

### Started, not yet landed (October 29 watch-list)

| Item | Where | State |
|---|---|---|
| Website accuracy | GS#3407; GS#3375 | open. Every PR so far is on staging only. A hand read found most of the identity check's rejects were the funder's own site (GS#3375) |
| Deep-pass source quality | GS#3337 | open; PR1–PR4 are promoted |
| Dagster outage | GS#3390 | open, although the #3391 pin is on main |
| AG consultant follow-through | AG#2338, AG#2553 | open. On 10-27 Nathan lifted the hold on AG#2338 and set its order: #1386, #2232, #2339–#2342, then #2553 |
| AG staging ahead of main | AG #2571–#2590; open PR #2592 (Archive replaces Delete) | not yet promoted |
| Secrets reconciliation sweep | OS#629 | open; the registry half is merged |
| New OverSteward defects | OS#631 (TD number re-issued), OS#632 (dead branch-push signal in the watchdog) | open |
| `ag_ops` www→apex 405 | OS#633, #562, #497, #481 | **four open issues for one bug.** OS#506 closed an earlier copy. The duplicates should be collapsed into one and the bug fixed |

**Unfiled intent seen in this pass's transcripts (flagged, not filed):**

- the dream prefilter misses a near-duplicate when the existing memory file
  was written by a live session without a `provenance` field. The 10-27 run
  caught one by hand;
- the Standing Orders layer is still 8 bytes under its budget. This run kept
  it flat only by writing every new fact at `tier: model`. OS#501 is still
  open;
- finalize left live-session residue for the store to commit again (eighteen
  runs in a row);
- every §3.19 unfiled item (carried).

## §3.21 Early November 2026 — AG goes after its crawl collapse, GS consolidates website resolution, and the estate map replaces architecture.md (reconciled 2026-11-05)

> Fifteenth dream-produced pass. It covers 44 transcripts: thirty-two were
> adversarial-reviewer verdicts, four were dream runs (one of them stopped at
> the weekly usage limit), and eight were working sessions. Three
> through-lines. **AG went after its Google crawl collapse.** The diagnosis
> found a second cause beside the May thin-content verdict: on 08-11 Google
> treated the host as unreachable, very likely because `/robots.txt` was served
> uncached from a stalling origin. Promote #2656 (11-03) caches robots.txt at
> the edge, answers degraded renders with 503 + Retry-After instead of a
> public 200, and splits the foundation sitemap by indexability tier. The
> checkpoint is 2026-11-30: 300 or more crawl requests a day means the halt was
> the main brake; under 100 means the quality verdict still governs. **GS
> consolidated website resolution.** Every provider now resolves through one
> confirm step, the finder's own write path and `llm_judge` are deleted, and a
> census test pins every writer of `foundations.website`. The re-verify of the
> `ok` cohort then hit the classifier denying production writes inside a
> Workflow, and was rebuilt to judge only, with the session applying (GS#3511).
> **OverSteward replaced `architecture.md` with `estate-map.yaml`** (OS#640),
> on 10-31, the same day it re-verified every row of the old document (OS#638). Nathan
> also ruled on 11-04 that a GS staging→main promote happens only on his
> express word or in the Tuesday promotion sequence. That retires the
> 2026-09-17 standing authorization for live-session promotes.

### Shipped (2026-10-29 → 11-05)

- **OverSteward.**
  - `architecture.md` re-verified against code (#639, OS#638), then replaced:
    the estate-map engine (#641) and the capability-keyed map (#642), AG's
    capabilities (#646, #647), GS's capabilities (#648), per-repo slices
    (#649), derived in-flight status per capability (#650), and
    `gs.website-resolution` after the 11-03 GS promote (#653). OS#640 stays
    open. AG (#2613, #2617), GS (#3457, #3461) and Fiscus (#134) repointed
    their `architecture.md` references and load their slice through the
    CLAUDE.md managed block.
- **AG — promote #2656 (11-03).**
  - Crawl and indexation: robots.txt edge caching and its 4xx/5xx refusal
    (#2640, #2643), robots.txt disallowing `/search/` and the `/gov/` query
    listing (#2644), 503 + Retry-After for degraded detail renders and hub
    outages (#2638, #2653), one sitemap section per indexability tier
    (#2649), a footer linking every served state hub (#2650), shared-recipient
    links only to indexable pages (#2648), `/gov-programs/` noindex,follow
    until enriched (#2646), Search Console 5xx retries in
    `monitor_indexation` (#2642), and the indexability cohort stored offline
    (#2632, #2654).
  - The beta comp retired in seven parts (#2601, #2604–#2607, #2610, #2618,
    #2621, #2622). AG#2577 stays open.
  - Programs: search and sort (#2590), and Archive in place of Delete (#2592).
    Also the contact card's IRS fields (#2598, AG#1846), concurrent research
    reads on the foundation page (#2612), the warmer's Sentry cron check-in
    (#2603), ruff B/BLE/ERA/T20 with a frozen baseline (#2616), and two
    layout fixes (#2594, #2596).
  - The GS pin did not move: the bump's regenerated mirror declares a foreign
    key to a view AG does not mirror (AG#2655, open).
- **AG (staging only, after #2656).** Hub rankings nofollow non-indexable
  funders (#2663). Deadline reminders and the digest read the Grant Deadlines
  board (#2668, AG#1386). Lifecycle email gains open and click tracking via
  Resend webhooks (#2670), a signed unsubscribe with a CAN-SPAM footer
  (#2673), and T-7/T-1/T-0 plain-trial countdown emails (#2675). The other
  email follow-ons are deferred to epic AG#2669.
- **GS — promote #3427 (10-29).** Website accuracy PRs 1–3 (#3414, #3415,
  #3417, #3419, #3420; GS#3413, GS#3416 and GS#3418 closed), the opportunity
  tracker's schema (#3421, #3422) and the pass-through schema (#3423–#3426).
- **GS — promotes #3495 (11-03) and #3520 (11-05).** Between them they carry
  everything merged to staging through 11-05. #3520 went out on Nathan's
  express word for the judge-only re-verify.
  - Funding authorities: the bids-page poller, extractor and recall gate
    (#3430–#3433, #3441, #3442; GS#3303 closed), multi-program sightings
    (#3435, #3436; GS#3323 closed), seeded websites (#3437), resolve and
    coverage fixes (#3445, #3447, #3449), and the `ag_research` views (#3448;
    GS#3305 closed). The research@ email intake (#3450–#3453) and its
    subscribe drain (#3455) are in, while GS#3304 and GS#3306 stay open.
  - Website consolidation: #3467, #3472, #3473, #3476, #3477, #3484, #3485,
    #3488, #3490, #3491, #3498 and #3500.
  - Website re-verify of the `ok` cohort (#3504–#3506) and its judge-only
    form (#3518, #3519; GS#3511 closed).
  - The gaudi floor goes to 0.4.1 (#3471), plus a ruff baseline (#3459) and
    small cleanups (#3513, #3514).
- **gaudi.** DOM-002 and SMELL-002 recalibrated (#278); SMELL-026 and ERR-007
  added (#279); 0.4.0 dated (#280); 0.4.1 released with SMELL-007's private
  call edges (#282, #283).

### Corrections to the §3.20 watch-list

| §3.20 row | Correction as of 2026-11-05 |
|---|---|
| Website accuracy, GS#3407; GS#3375 | GS#3407 open; GS#3375 closed. PRs 1–3, the consolidation and the re-verify are all on main |
| Deep-pass source quality, GS#3337 | open |
| Dagster outage, GS#3390 | still open |
| AG consultant follow-through, AG#2338, AG#2553 | both open. #1386, first in Nathan's 10-27 order, is on staging (#2668) |
| AG staging ahead of main (#2571–#2590, PR #2592) | promoted in #2656 |
| Secrets reconciliation sweep, OS#629 | open |
| OS#631, OS#632 | both open |
| `ag_ops` www→apex 405 — OS#633, #562, #497, #481 | **still four open issues for one bug**, none collapsed or fixed |
| Funding-authority map, GS#3295; GS#3303–#3306, #3323 | GS#3295 open. GS#3303, #3305 and #3323 closed. GS#3304 and #3306 open with their code on main |
| Operator steps | TD77 closed since 10-29. Still open: TD3, TD11, TD20, TD46, TD56, TD61–TD64, TD67–TD70, TD74, TD76, TD80, TD89–TD96, TD98 and TD101. Added and open: TD107, TD110, TD111, TD113, TD114, TD118 and TD120 |
| Every other §3.20 carried row | not re-checked this pass except: AG#2467, #2457, #2473, #2486, #2356, #2475, #2481, #2424, #2324, #2353 and #2228 are open; GS#2452, #2464, #2466, #3296, #3116 and #3069 are open; OS#525, #526, #534, #572, #573, #574, #602, #605 and #609 are open |

### Started, not yet landed (November 5 watch-list)

| Item | Where | State |
|---|---|---|
| Crawl recovery checkpoint | AG#2625 and the 2026-11-30 decision | open; read the crawl-requests-per-day number from Search Console on 11-30 |
| GS pin bump blocked | AG#2655 | open; AG prod still pins the older GS main |
| AG region move to us-east4 | AG#2611 | open; a rehearsal ran this week |
| Beta comp retirement | AG#2577 | open with all seven parts on main |
| Email follow-ons | AG#2669 | deferred until after the SEO bugs and the mobile work |
| Estate map | OS#640 | open; the map, slices and status command are merged |
| Review and dispatch tooling found this week | OS#645, #651, #652 | open: bare `ruff` not on PATH in a GS worktree, the GS lite gate skipping the boy-scout ratchet, and the review assembler running an installed gaudi when reviewing gaudi |
| Outreach and secrets | OS#644 (live outreach email sent from untracked files), OS#637 (SMOKE_PROBE_TOKEN registration) | open |
| Flaky backup test | OS#643 | open |

**Unfiled intent seen in this pass's transcripts (flagged, not filed):**

- the dream cycle's `/tmp/dream` paths are fixed and never cleared. This run
  found 42 numbered extract files left by the 11-01 and 11-02 runs under the
  same names, pointing at other sessions, and moved them aside before
  extraction;
- `finalize` commits only the files it writes. The live-session residue it
  leaves is nonetheless indexed by the `MEMORY.md` it commits, so the store's
  HEAD named files it did not contain until this run committed them by hand
  (nineteen runs in a row);
- `finalize` never pushes `steward-memory`; it is four commits ahead of
  origin;
- `dream.py supersede` stamps `superseded_by` before rendering the index, so
  an over-budget layer leaves the marker written and `MEMORY.md` stale. This
  run trimmed Graveyard digests to 24,982 of 25,000 bytes (OS#501);
- AG's weekday outreach-email timer died on a DNS failure after a WSL sleep and
  sent nothing, with no retry and no alert;
- every §3.20 unfiled item (carried).

---

## §3.22 Second week of November 2026 — the line stops on a red CI, and the Tuesday promotion returns (reconciled 2026-11-10)

> A short pass, hand-run at Nathan's word after the 11-10 Tuesday promotion,
> five days after §3.21. Two through-lines. **A red CI now stops the line.**
> An open `ci-red` issue blocks dispatch on its repo, and the opening of a GS or
> AG staging→main promote (OS#657, I-23). `ci_red.py` became the eighth
> session-start sweep. **The weekend delegation gave way to the Tuesday
> sequence.** Under Nathan's 11-07 weekend delegation, GS promoted five times
> between 11-06 and 11-08 (the funding-authority ladder, national directories
> and workforce boards). The 11-10 Tuesday sequence then promoted both repos in
> lockstep: GS first, with its two additive migrations applied about 90 s
> after the merge, then AG on the bumped GS pin.

### Shipped (2026-11-05 → 11-10)

- **OverSteward.**
  - The ci-red line: GS staging's `ci` documented as a post-merge watchdog
    (#656), intake stopping on an open `ci-red` issue (#659), the hook
    refusing a staging→main promote while one is open (#663), the `ci_red`
    sweep and its `record` verdicts (#666), and the close-out across the AG
    card, the copy-drift test and the estate map (#670).
  - Dispatch agents: a subagent never runs a confirmation-gated command (#675),
    and a held confirmation prompt is detected, with each report's duration
    checked against its stamps (#676). Doctrine promotion from the dream
    cycle (#667).
- **GS — promotes #3554 (11-06), #3570 and #3575 (11-07), #3599 and #3611
  (11-08), #3672 (11-10).**
  - #3672 carried 164 commits: `funding_authority_subrecipients_v` and
    `funding_authority_listings_v` (`d036206ba84b`, `7114dc2a72fb`; 20,219
    and 1,877 rows at apply), Dagster storages pinned to the psycopg2
    scheme ahead of SQLAlchemy 2.1, and crawl and discovery fixes
    (403-wall and challenge halts, sitemap candidate caps, subpath website
    selection). The back-merge was #3674. The detached crawl checkout was
    re-pinned to `cfd7bb25`.
- **AG — promotes #2732 (11-06) and #2825 (11-10).**
  - #2732: multi-seat Builder, the lifecycle notification registry and
    unsubscribe, trial-expiry and upcoming-grants emails.
  - #2825 (266 commits, GS pin bumped to `cfd7bb25` by #2824): Consultant
    Builder (#2799, shipped dark until `STRIPE_PRICE_CONSULTANT_BUILDER` is
    set), Consultant Pro naming, client switch and Monday roll-up (#2553),
    service counties and viewer service area, the trial seat cap, merge
    organization, the gov-agency ladder and money-trail modal (#2490), and
    stepped and finish-setup emails. The back-merge was #2826. The help-centre
    reconcile was #2828.

### Started, not landed

| Item | Where | State |
|---|---|---|
| Production `daily_lifecycle` chain omits three commands | AG#2829 | `send_trial_notifications`, `send_upcoming_grants` and `recount_consultant_agencies` never run in production; dry-run first, then add |
| GS Dependabot red | GS#3668 → #3670 | waits on TD129 (`DEPENDABOT_EXPORT_PUSH_TOKEN`); PR #3667 carries a major pypdf bump to check against GS#2602 |
| Find past grants spinner | AG#2830 | Nathan's 11-10 ask; dispatched |
| Help articles over 1,400 words | AG help drafts | the coherent split was approved 11-10; dispatched |

## §3.23 Mid-November 2026 — AG goes after Google's attention with a crawl monitor, two hubs and an experiment, and the dream cycle learns to check its own laws (reconciled 2026-11-17)

> A dream-cycle pass, seven days after §3.22. Three through-lines.
> **AG treats Google's indifference as something to measure.** The 11-15
> crawl audit found Google reading about three foundation pages a day. In
> response, the estate built `monitor_crawl` (AG#2948–#2951), which reads what
> Googlebot fetched at the Cloudflare edge and what Search Console decided.
> It shipped `/foundations/` and `/grants-for/` as linked hubs, made the thin
> `/data/` page real, and started a pre-registered 40-page Request Indexing
> experiment (AG#2952). **Both repos promoted on Monday 11-16**, on Nathan's
> express word, through the Tuesday sequence. **The dream cycle took on
> governance of its own store**: a run lock, store health against a ceiling,
> and a correction pass that re-checks Laws and Habits against the code.

### Shipped (2026-11-10 → 11-17)

- **OverSteward.**
  - Dream: an exclusive run lock so the timer and a session's `/dream`
    never write the store at once (#694). `store-health` added the
    dangling-link queue and the store-size ceiling (#697). The correction
    pass shipped in three parts: a read-only worklist (#698), worklist
    evidence (#701), and verdicts with a closing-row ledger (#704).
    Finalize now commits `MEMORY_FULL.md` beside `MEMORY.md` (#721).
  - Review loop: a headless reviewer that exits with no verdict is caught,
    and its blind round's scratch copy is recovered (#688, #689).
  - Lite gates run bandit as each repo's full gate does (#684). AG's lite
    gate runs pytest on the worktree bench and the gaudi ratchets (#683).
  - CI red: a `fixed-in-place` verdict for a red PR fixed by a later head
    (#687), and `ci_red.py rerun` for an orphaned run (#707).
  - `worktree_doctor`: teardown refuses when docker cannot list the bench
    (#718). A repo may declare it has no bench (#722). An unconfirmed
    database drop exits 3 (#726). `is_tracked` reads only git's exit 1 as
    untracked (#715).
  - `ag_ops`: defaults to the apex and refuses to follow a redirect on a
    write (#720) or across origins on a read (#724).
  - Dispatch: `/stepping-away` loads the queue and takes Nathan's word
    before he leaves (#686). Endless process-substitution waits are refused
    (#725, after OS#723's 115 spinning processes).
  - Estate map: memory cites are checked against the store (#706). The CI
    checkout shape and S-1 view count are corrected (#728). What AG reads of
    `gs.authority-map` is named (#710), and its target is set to the complete
    government-funder map (#729). AG's 25 orphan modules are claimed, 0
    orphans (#731).
- **GS — promote #3887 (11-16, 13:42Z).** It shipped about 33 PRs of
  government-funder-map work. Four additive migrations were applied under
  the delegated arm about a minute after the merge, and all seven services,
  both Dagster ones included, reached the promoted commit. The detached
  crawl checkout was re-pinned, and the back-merge was #3889. The promote
  went in off-cadence and over an open `ci-red` issue (#3886, an unmerged
  Dependabot PR), with both overrides recorded.
- **AG — promote #2973 (11-16, 14:14Z), back-merge #2975.**
  - The `/foundations/` directory hub, with per-state counts behind a count
    cache. Every breadcrumb is now rooted at `/foundations/` (#2963–#2965,
    AG#2953). A fix to the nationwide count lowers the home page map's
    totals.
  - `monitor_crawl` part 1: the Cloudflare analytics connector (#2962) and
    the command (#2967). Its first live read matched the audit's seven daily
    counts. Part 3's first half, the experiment panel table with its
    pre-registered arms (#2971), also shipped.
  - `/data/` is noindex and unlisted until it has figures (#2968).
    `refresh_press_stats` now runs in production's `daily_lifecycle` chain,
    a Railway config change on Nathan's word, so the page shows its figures.
  - Sitemap rows dated only by the March ProPublica load publish no
    `lastmod` (#2970, 1,204 entries).
  - 13 Grant Studio PRs: Open Items, answer history, revise by instruction,
    letters of inquiry, the fact sheet and packet, tables, copy and
    replace, and the Reference documents pane.
  - After the promote: 9,779 indexable funder pages were sent to Bing
    through IndexNow. The `/grants-for/` hub shipped as hotfix #2981
    (back-merge #2983), judged by Gemini before review and at 4.7 in round 2.
- **AG — on staging for the next promote.** `monitor_crawl` parts 2–4: the
  Search Console inspection ledger (#2986),
  the stored Googlebot fetch ledger and schedule (#2987, #2988), and
  inspection targets and `--report` (#2989, #2990). Three help-centre PRs:
  the directory reconcile (#2976), the Studio corrections (#2978), and a
  new "Letters, Fact Sheets and Tables" article with its screenshot rows
  (#2984).

### Corrections to earlier sections

- §3.22 listed AG#2829's three missing `daily_lifecycle` commands. A fourth,
  `refresh_press_stats`, was found missing and added on 11-16. That pass
  added only it, and AG#2829 is still open for the original three.

### Started, not landed

| Item | Where | State |
|---|---|---|
| Request Indexing experiment | AG#2952 | 9 request pages submitted 11-16, the rest 11-17/18 at about 10 a day; day-7 and day-14 readings about 11-25 and 12-02 |
| `monitor_crawl` live | AG#2948–#2951 | on staging; needs the next promote, the Railway service (`0 4 * * 4`, its token on that service only), and one forced failure seen red |
| Estate-map claims for the new `apps/seo` modules | estate-map.yaml | owed after the promote; GS has 47 unclaimed files from the government-funder map, and who claims them is open |
| GS pin bump | AG#2972 | draft by design; needs a look at the GS changelog before the next AG promote |
| Standing Orders 200-line cap | OS#730 | the gate checks bytes, not the loader's line cap |
| Smoke flake at 390px | AG#2985 | the request-intercepting helper hangs on a reset; filed |
| Product gaps found by the docs agent | AG#2979 (`tribe`), AG#2980 | a letter's funding period always reads "[not set]"; a help line claims the AI checks the application page |

### Intent not yet filed (flagged by the dream cycle)

- **Deterministic estate-map upkeep.** Generated size lines, a nightly check
  with one rolling issue, staging-aware claims, coverage for the other four
  repos, and a `claim --suggest` verb. Nathan set it for scoping on
  Wednesday 11-18, so it is not filed yet.
- **AG Pro allowance.** Nathan is weighing cutting Pro's 20 applications a
  month after a costly Claudian session. The proposed order is to measure
  with `generation_costs` and add a per-org generation budget before
  changing the allowance. No ruling yet.

## §3.24 Late November 2026 — GS promotes the government ladder six times, AG ships county hubs, agency pages and billing hardening, and OverSteward teaches its guards to read the shell as the shell does (reconciled 2026-11-25)

> A dream-cycle pass, eight days after §3.23. It was drafted on 11-24
> and extended on 11-25 through that day's Tuesday promotes. Three
> through-lines. **GS promoted to main six times in seven days**
> (11-18 → 11-24). It
> carried the government-funder map's agency pass, county and city hubs,
> slug history and the DC seed. It also rebuilt the IRS BMF sync after the
> sync hit Neon's transaction limit. **AG promoted twice on 11-19** and
> shipped two hotfixes. The promotes took the county hubs, the state city and
> county directories and the noindexed agency pages live. **The Tuesday
> promote on 11-24** (AG #3086) took the billing hardening and the ops
> corpus page live. **OverSteward spent the week
> on its guards**: about fifteen PRs line up the shared lexer and
> `guard_gate_pipe` with how the shell reads quotes, comments and line ends.
> It also fixed sow's verify run, the lite gates and the board's pagination.

### Shipped (2026-11-17 → 11-24)

- **OverSteward.**
  - Guards: the shared lexer's comment rule follows the shell's (#778).
    The lexer ends a command where the shell does in a multi-line command
    (#788, #790), and nested quotes pair as the shell pairs them (#808).
    Every guard also decides under the nest-true reading (#811).
    `guard_gate_pipe` reads line boundaries and vouched commands correctly
    (#784, #816, #818). The promote guards read text the lexer rejects
    before they decide (#797). A read of the hooks-path setting passes, with
    a fail-closed neighbour rule and a closed grep-option list (#795, #824).
    A delete confined to the session's own scratchpad stands down (#826).
  - Guard replay: the destructive-command gate replays over recorded Bash
    commands (#771). It gained a `misread` verdict and a readiness line
    (#799). `sync-status` audits hook registration on each repo's origin ref
    (#774).
  - Sow: the target venv is linked before the commit, and a target with no
    `make verify` is pushed (#806). Every run unregisters its worktree and
    drops an unpushed sync branch (#813). `--verify` runs a uv target's gate
    in a worktree venv built from its own `uv.lock` (#829).
  - Dev cards: lite gates call every tool through the worktree venv (#830).
    The cards state the measured merge posture of four repos (#805) and
    name catalogue entry 15, the grant row, beside 13 and 14 (#767). The
    adversarial reviewer gained a catalogue row for every write that grants
    something (#762). A public repo's review narrative names private issues
    by number only (#769).
  - Tests keep a git hook's `GIT_*` variables out of their scratch repos
    and `gh` calls (#810, #814).
  - Board and brief: issue and label lists are paged to their end, proved
    against `totalCount` (#833). GS passing 500 open issues had stopped
    the nightly abandoned-work sweep for eight nights. A known failure now
    names the crash by signature, not only the service (#834).
  - The worktree doctor reads only its own checkout's bench when it names
    databases (#835, closing OS#480). A same-named worktree in another repo
    had let a teardown try to drop that repo's test databases. It was
    deployed by sow to fiscus (fiscus#139), GS (#4104) and AG (#3089).
  - `/rulings` puts every open decision to Nathan by click-through (#789).
  - Backup health gained AG and GS restore rows, RED past 35 days (#759).
  - `ag_ops` prints each waiting row in full (#741). Transcripts split on
    `\n` alone (#744).
  - Estate map: the agency-pass modules and 18 + 4 GrantSpider orphans
    are claimed (#739, #746, #776). County hubs (#749), the Bing CLI (#733)
    and the resilience epic's liabilities (#764) are added. The architect
    card states its brief contract (#735).
- **GS — six promotes.**
  - #3906 (11-18): county and city hubs, GS side.
  - #3955 and #3973 (11-19): the agency pass up to the bench, profile
    tables and views, slug history, and the five-year area window.
  - #4048 (11-23): the government ladder.
  - #4081 (11-24): the BMF sync rebuilt as a per-region COPY with one
    transaction per region (GS#4076, #4080), ladder guards for NYC and for
    cut-off, township, interstate and river names (#4052, #4070), DC seeded
    as its own state-level body (#4068, #4073), and
    `ag_research.corpus_status_v` (#4065).
  - #4099 (11-24, the Tuesday promote): E9 joins by display name and the
    agency core, the FL and NC seed folds (#4086–#4088), and the E9 naming
    guard, which holds a cut, stateless or local name (#4090). It also
    carried funding-profile template v7, which fixes the scholarship branch
    (#4096), and the nightly quality audit as a Dagster asset with its CLI
    (#4097, #4098), its schedule shipped stopped. No production migration
    was needed. Back-merge #4101.
  - On staging after #4099: the FL 11th Circuit State Attorney renamed
    apart from the courts, and ND's Health and Human Services seeded as one
    node carrying both UEIs (#4103). This replaces #4088's FL fold, so
    `authorities load --state FL` waits on the next promote.
  - The seven GitHub Actions data-quality schedules were retired (#4062).
    Under Nathan's ruling on GS#4055, the checks that matter move to
    Dagster.
- **AG — promotes #3017 and #3021 (11-19).**
  - These shipped the county hub page, the state city and county
    directories and their trails, the hubs' sitemap sections and
    cross-links, the five-year filing window, and one funding body's page at
    `/gov/agency/<st>/<slug>/` (noindex) with its "Who it funded" section.
  - `monitor_crawl` parts 2–4 also reached main.
  - Hotfixes: hub cache warming (#3023), and one Checkout fulfillment
    function for the return and the webhook (#3041).
- **AG — promote #3086 (11-24, the Tuesday promote).** Back-merge #3088.
  - Billing: an entitlement census with a report-only reconciler
    (#3044, #3046), Stripe webhook outcomes recorded and failures alerted
    (#3053), bounded replay (#3054), and prepaid seat pools (#3049).
  - Capacity: no DB connection is held through AI provider calls
    (#3061, #3076). The load-test bench (#3058) and a tenancy sweep across
    every object route (#3056) also landed.
  - The rest: the restore drill (#3050), the `/ops/corpus/` quality and
    enrichment page (#3084, #3085), and transient URL Inspection timeouts
    (#3082).
  - Six migrations rode with it (billing 0006–0010 and the research corpus
    view 0033). They were applied before the promote, because AG staging
    shares production's database.
- **Data runs on 11-24.** The IRS BMF sync, 11,191 new 990 facsimiles,
  126,123 funding profiles rewritten on template v7, and 82,823 fiscal
  synopses re-rendered.
- **GitHub Actions did not run on 11-24.** PRs that day were gated on the
  local `make verify` alone.

### Corrections to earlier sections

- §3.23 listed the GS pin bump (AG#2972) as a draft. It merged, followed by
  #3015 and #3022.
- §3.23 listed `monitor_crawl` as on staging. Parts 2–4 reached main with
  the 11-19 promotes. Its Railway service and a forced red are not verified
  here.

### Started, not landed

| Item | Where | State |
|---|---|---|
| Request Indexing experiment | AG#2952 | day-7 reading was due 11-24 and is not posted; day-14 due 12-01 |
| Resilience epic | OS#750 | open; children include restore drills on a timer (#823) and a token-cost measure (#822) |
| Funding-profile scope over ~200k ids | GS#4085 | open; one transaction across every chunk hits Neon's 600 s limit |
| Guard residue | OS#792, #815, #817, #819, #825 | open; the remaining guard misreads and the per-command override |
| Estate-map drift | OS#785 | open; measured sizes, a nightly check and suggested claims |
| Standing Orders line cap | OS#730 | open; the gate checks bytes, and the 11-24 dream run needed a trim to fit the byte budget |

### Intent not yet filed (flagged by the dream cycle)

- **The held-prompt watch missed two stuck agents.** The 11-23 dream run
  flagged that `dispatch_run.py prompts --watch` reported nothing on two
  long runs. No issue is filed.
- **The AG ops nightly corpus page's schedule.** Nathan asked for the page
  to run nightly (GS#4055 ruling). The page is live, and the GS quality
  audit that feeds it ships with its Dagster schedule stopped. The first
  production run was made by hand on 11-24. Whether the schedule is on is
  not verified here.

## §3.25 Early December 2026 — GS and AG promote off-tempo through the corporate-foundation and enrich-drain fixes, GS lands the Catholic giving tables, and OverSteward takes on Grokbot (reconciled 2026-12-12)

> A dream-cycle pass, seventeen days after §3.24. Three through-lines.
> **GS promoted to main eleven times** (11-26 → 12-10), most of them
> off-tempo, then shipped two hotfixes on 12-12. AG promoted seven times and
> shipped one hotfix. Each promote is named here by its title only; its
> contents are not itemised. **GS's six-part Catholic giving chain closed**,
> and AG's three-part hub build is open behind it. **OverSteward registered
> marketing-manager as a dispatch target and took on Grokbot**, the outside
> marketing agent. Grokbot got a ninth session-start sweep that also reads
> its CRM task inbox. The estate map gained the CRM capability, its seam and
> invariant I-24.

### Shipped (2026-11-25 → 12-12)

- **OverSteward.**
  - Grokbot: the estate map records the outreach agent and its issue seam
    (#862). The ninth session-start sweep lists open `grokbot` issues and
    their recorded verdicts (#863), and it reads Claude's 3p task inbox too
    (#871). The map gained the outreach CRM, the Grokbot task channel and
    I-24 (#872).
  - Registry: marketing-manager is a dispatch target, with its context,
    dev card, doctrine lists and estate-map rows (#842). Its merge-method
    exception was dropped once the repo's settings matched (#850).
  - CI red: a watched workflow whose run never started (the 11-27 billing
    refusal) reads as could-not-look, not as a clean line (#844).
    `guard_promote_ci_red` checks `gh pr merge` of a promote, not only
    opening it (#840).
  - Dispatch: the watchdog reads the dispatch worktree, not only the remote
    branch (#845). A trajectory note is named by its branch, never by a
    predicted PR number (#846).
  - Doctrine and cards: lite gates run every ratchet their full gate runs,
    and run again after each round (#854). AG tests seed migration-seeded
    editable rows from current code (#848). `worktree_db.py` is required
    wherever the doctor is (#852).
  - Remote Control replaces Happy as the phone transport (#858).
- **GS: eleven promotes and two hotfixes.**
  - #4120 and #4127 (11-26, off-tempo): the corporate-foundation fix, in
    two parts.
  - #4164 (11-28) and #4196 (11-29), both off-tempo: enrich-drain fixes.
  - #4223 (12-01).
  - #4230 (12-02) and #4236 (12-03): Wyoming local seeds and a Johnson
    County funder.
  - #4263 and #4275 (12-05): the exit from PyMuPDF, Wyoming boards and
    captures, then recency pass-through, Wyoming slugs, Michigan and
    Massachusetts seeds, and mark-stale.
  - #4339 (12-08, the Tuesday promote): the parent-site rule, garbled
    schemes, and the grants cover index.
  - #4369 (12-10, out of cadence): the Catholic giving tables and views,
    and the website-find cohorts.
  - Hotfixes #4388 and #4391 (12-12): the sitemap-queue drain refuses
    pages that are cleared, off-host or retired. Website clears now retire
    queued pages, and a cleanup repairs the links the drain had made to
    cleared websites (GS#4384).
- **GS: the Catholic giving chain** (GS#4357–#4362) is closed. It covers
  the tables, the `ag_research` views, the Catholic-recipient rule and focus
  thresholds, the measurement, fingerprints and census, and a weekly
  Dagster asset. This follows Nathan's 12-10 ruling on Catholic-focused
  funder hubs.
- **AG: seven promotes and one hotfix.** #3101 (11-25, page speed) and #3110
  (11-26, the corporate-foundation label) were off-tempo. Then came #3132
  (11-28), #3156 (12-01), #3172 (12-02, gaps in the government-ladder
  topics), #3273 (12-08) and #3302 (12-10, out of cadence). Hotfix #3117
  (11-27) stops onboarding step 2 from re-reading the website over saved
  answers.

### Corrections to earlier sections

- §3.24 listed the Request Indexing experiment (AG#2952) as started, not
  landed, with its day-7 reading unposted. The issue is closed.
- §3.24 listed `OS#817` and `OS#825` among the guard residue. Both are
  closed; #792, #815 and #819 remain open.

### Started, not landed

| Item | Where | State |
|---|---|---|
| Catholic funder hubs, AG side | AG#3293–#3295, OS#869 | open: models and ranking service, the hub pages, sitemap and indexation; the estate-map claim |
| 990-PF read-back speed | GS#4254 | open; a faster reader was measured, but its text differs from the current stack's, and no ruling has been made |
| Funding-profile scope over ~200k ids | GS#4085 | open; still one transaction across every chunk |
| Correction pass, second half | OS#691 | open; the `corrected` and `superseded` verdicts are not built yet |
| Dream timer cannot launch the reviewer | OS#866 | open; `claude` and `jq` are not on the timer's PATH |
| Review wait keyed on a shared done-file | OS#864, #868 | open |
| Shared-scratchpad collisions between dispatch lanes | OS#737, #760 | open; recurred on 12-10 and 12-11 |
| Standing Orders line cap | OS#730 | open; the 12-12 dream run again hit the byte budget, by 109 bytes |
| Resilience epic | OS#750 | open |

### Intent not yet filed (flagged by the dream cycle)

- **A "retry after" mark for GS's website find-pull**, proposed in the
  12-10 session. GS#3549 covers the verify pull, not find-pull. No GS issue
  is filed; the detail belongs there.

## §3.26 Mid-December 2026 — GS rebuilds the matchmaker on Voyage embeddings and a grant backtest, AG splits staging onto its own database and captures match signals, and the estate declares its north stars (reconciled 2026-12-20)

> A dream-cycle pass, eight days after §3.25. Three through-lines. **GS's
> Epic 1 (GS#4441), the matchmaker and vector-search overhaul**, landed on
> staging in twenty-nine PRs: a shared Voyage connector, 512-d v2 vectors, a
> golden eval, a recipient-disjoint grant backtest, standing IRS facts in
> `foundation_facts`, one shared `grantspider.matchmaker`, and an HNSW
> recall canary. GS promoted to main five times, all off-tempo on Nathan's
> word. **AG split staging onto its own database** (AG#3372; I-22 retired,
> I-25 added) and built the match-signal epic (AG#3429) end to end, then
> wired the Voyage semantic arm and free-text matching behind it. AG
> promoted once and shipped two hotfixes. **The estate declared its north
> stars**: AG and GS each carry a north-star doc and scorecard, issues carry
> a `North star:` line, and the weekly north-star review is the tenth
> session-start sweep.

### Shipped (2026-12-12 → 12-20)

- **OverSteward: fifteen merges.**
  - North star: the `North star:` line on issues with a dispatch preflight
    notice (#898); the weekly north-star review as the tenth session-start
    sweep (#899); the dev, architect and reviewer cards read a repo's
    north-star doc (#894); AG's north star declared in the registry (#901)
    and GS's weekly scorecard switched on (#910).
  - Backup: the monthly WSL export is retired; the restic backup carries the
    rebuild manifest of the system layer (#896).
  - Liveness: heartbeats for crons that must print a fresh row (#878); a cron
    redeployed since its last tick awaits its first run (#879).
  - Railway cron: a cron can be built from its own repo when no sibling fits
    (#876); the read-back settles before a mismatch is called (#877).
  - Estate map: Epic 1's Voyage target shape, the S-2 flow and the I-9
    exception (#887); I-22 retired and the staging boot-guard invariant I-25
    added, with the docs-author two-database flow (#890); seam A — AG grades
    match signals and only aggregates reach GS (#911); I-26 records GS's data
    layers and organization root (#917).
  - Gates: bare pytest and gaudi stay out of local working directories (#882).
- **GS: five promotes, no hotfixes.** #4412 (12-14) and #4480 (12-17), both
  out of cadence on Nathan's word; then three on 12-18: #4491 (the
  government public-source list and the Voyage 507 retry), #4499 (eval
  ranking variants and bounded Neon waits) and #4505 (v2 source text v3 and
  the local boost, with its migration). Each promote is named by its title
  only.
- **GS: Epic 1 on staging** (GS#4441). The shared Voyage connector (#4451);
  the 512-d `vector_v2` schema with geo eligibility, dirty flags and the
  match v2 functions (#4447); the 50-nonprofit golden eval (#4446); v2
  source text, cohorts and loaders (#4456), the refresh service (#4458), the
  refresh CLI with its promoted-main guard (#4462), the Dagster assets with
  STOPPED schedules (#4467) and the retired N+1 stale scan (#4469); eval
  ranking variants and the Voyage rerank (#4497, #4498); source text v3
  (#4504). Then the turn Nathan called for on 12-18: the backtest's
  recipient-disjoint time-split pools (#4512) and its runner, popularity
  baseline and cost guard (#4529); standing IRS facts in `foundation_facts`
  with a dry-run-first writer and zero-LLM Part XV facts (#4515, #4518,
  #4519), and source text v4 rendered from facts (#4523, 1 of 5); the
  grantmaker-status gate on the v2 pool (#4526); `grantspider.matchmaker` at
  parity with the v2 function, read by the eval (#4530, #4532); the armed
  single-index reindex (#4537) and the nightly HNSW recall canary read by
  `dq health` (#4544, #4545); the north-star scorecard (#4470) and its Match
  Quality row re-pointed at the backtest gate (#4541); the data-architecture
  page and table-layer manifest (#4538).
- **GS: the rest.** Form 990 mission text (#4421); `period_begin` and the
  return indicators (#4422, #4423); the Part XV future-commitments total
  (#4438); the collapsed-grant replay in two parts (#4439, #4445); grant
  rollups and the funding-stats view (#4427, #4429–#4431); CSR import and
  review (#4396, #4397); five display-name fixes (#4402–#4408); the 990-PF
  read-back on pypdfium2 (#4400); Wyoming's remaining local funders (#4479);
  AG's five non-public government sources excluded (#4487).
- **AG: one promote and two hotfixes.** #3355 (12-14, Nathan's word: the
  Google allowlist, the seven-day home page and core-page edge cache).
  Hotfixes #3379 (12-15) and #3420 (12-17), each named by number only.
- **AG: staging on its own database** (AG#3372). Staging refuses to boot
  unless its tenant database is `aigranthelper_staging` (#3410); the
  shared-database guards are retired (#3411); `seed_staging` refuses any
  other database (#3397); public content is exported and imported by
  allow-list (#3400); Docs Refresh seeds staging's database and publishes to
  production's (#3403), after the docs workflows wait for production to
  serve the pushed commit (#3399); a staging guard (#3451); a dry-run lister
  (#3449); comments and docstrings no longer say the databases are shared
  (#3446).
- **AG: the match-signal epic** (AG#3429), then the Voyage arm. The read-only
  signal report (#3441); impressions carried into saves (#3447, #3448); a
  carried click (#3456), `deadline_tracked` (#3459) and dwell recorded only
  after a stored Accept (#3461); behaviour labels graded from interactions
  (#3462) and each match function evaluated against them (#3464); one stored
  excluded set via `Organization.is_internal` (#3472). Then the semantic arm
  embeds the query with Voyage (#3470), each program's query vector is stored
  on save (#3471), and free-text matching lets a user describe what they
  need funded without a program (#3473, #3478, #3482), with the GS pin bumped
  for it (#3135).
- **AG: the rest.** The two-step onboarding wizard ending in the site tour
  (#3315, #3316); signup confirmation made easy to finish (#3318); the
  Google allowlist stack (#3350–#3354); the North Star docs (#3422) and the
  scorecard command (#3433); Grant Studio routes each task to one model and
  drops the picker (#3430); About This Funder (#3378) and the Add-website
  control (#3369); community-foundation programme pages (#3386, #3389);
  sortable application and client-report tables (#3362, #3363); two
  hardening PRs (#3391, #3392).

### Corrections to earlier sections

- §3.25 listed GS#4254, the 990-PF read-back speed, as open with no ruling.
  It closed on 12-13: #4400 reads the return back with pypdfium2.
- §3.25's watch-list row for OS#505 did not exist; the seam question it
  names was ruled on 12-19/20 (AG reads GS only through `ag_research`
  views; existing direct reads move behind views), which unblocks GS#2712
  and GS#917. The OverSteward issue is still open and wants closing against
  the ruling.

### Started, not landed

| Item | Where | State |
|---|---|---|
| AG production cutover to the Voyage matcher | AG#3466–#3468, GS#4522, GS#4533 | waits on the 12-22 promote and the armed one-time reindex (TD189), not on the canary |
| HNSW recall canary threshold | GS#4542 | open; 90/100 reads RED on a healthy fresh index; Nathan picks the threshold before it goes live |
| Matching text from facts, the one re-embed | GS#4511 | 1 of 5 merged; `foundation_facts` (GS#4510) is in |
| Government-opportunity embed redesign | GS#4528 | open; the refresh schedule stays stopped until the redesign, per Nathan |
| Postgres 1,600-column cap on round-trip tests | GS#2478 | open; Nathan refused a patch and asked for research into the root cause |
| DuckDuckGo website resolver retirement | GS#4543 | open; three code-only PRs; a durable website-discovery design is owed |
| Analytics consent follow-up | AG#3460 | open |
| Catholic funder hubs, AG side | AG#3293–#3295, OS#869 | open |
| Funding-profile scope over ~200k ids | GS#4085 | open |
| GS restore drill | OS#823 | the 12-20 lane held it for disk headroom; the marker lapses 12-25 |
| Correction pass, second half | OS#691 | open |
| Dream timer cannot launch the reviewer | OS#866 | open |
| Review wait keyed on a shared done-file | OS#864, #868 | open |
| Shared-scratchpad collisions between dispatch lanes | OS#737, #760 | open; recurred 12-18 (two AG agents shared one scratch folder) |
| Standing Orders byte budget | OS#730 | open; the 12-20 dream run was over by 2,601 bytes and trimmed by demoting twelve notes to `tier: model`; the store is over all three of its ceilings |
| steward-memory push | — | the dream cycle commits to the private store but never pushes it; no issue filed |
| Resilience epic | OS#750 | open |

### Intent not yet filed (flagged by the dream cycle)

- **Atlas, the codebase-visualizer plugin**, evaluated in the 12-20 session:
  install its skill only, from a clone pinned to a known commit, since its
  table reader does not see Django or SQLAlchemy models and its hooks
  snapshot the working tree every turn. Nathan's own idea, so it goes to the
  Estate Idea Incubator, not GitHub.
- **The "retry after" mark for GS's website find-pull** (§3.25) is still
  unfiled; GS#3549 still covers only the verify pull.

## §3.27 Late December 2026 — GS builds the evidence for its matcher and hardens its crawl and federal data, AG builds the card at signup and leaves it off, and OverSteward pays down forty-odd of its own defects (reconciled 2026-12-27)

> Written on the night of the 12-26 promotes, a week after §3.26. Three
> through-lines. **GS promoted ten times**, most of them off-tempo on
> Nathan's word: the matcher's feature dump, weight fitter and graded
> labels, facts kept without a full profile, causes for funders and
> recipients, and a run of fixes that let a federal refresh survive a
> deploy. **AG promoted four times.** The last carries the whole card-at-signup
> build (AG#3263) switched off, first-run matches from the mission statement,
> and a plainer Grant Studio. **OverSteward merged more than forty PRs**,
> nearly all against its own sweeps, guards, review loop and dispatch cards.

### Shipped (2026-12-20 → 12-27)

- **GS: ten promotes, no hotfixes.** #4569 (12-21, the Monday sequence, with
  its migrations), #4581, #4591, #4610, #4614 and #4618 (12-22), #4628 and
  #4645 (12-23), #4699 (12-26, two migrations) and #4733 (12-26 evening, no
  migrations, in place of the 12-29 Tuesday promote).
- **GS: the matchmaker** (GS#4517, GS#4511, GS#4502). Match documents rendered
  from facts, with their dry run, caps and production guard (#4548, #4550–#4552,
  #4554, #4555);
  a weight-free `match_candidates_v2` (#4556); one seeker profile and query
  renderer for GS and AG (#4558); the ranker over stored signals (#4560); the
  rerank through `match()` (#4557, #4561); the feature dump and train-only
  weight fitter (#4576, #4577); label pools, store, packets and graded metrics
  (#4572–#4575, #4589). A state's search reads that state's own vectors
  (#4653), and giving states come from all grants since 2020 (#4681).
- **GS: giving and names.** Funder causes from their own giving (#4638, #4683,
  #4686), keeping tax year 2022 through 2027 (#4714, #4720); recipient causes
  matched weekly by name (#4639, #4644, #4652); placeholder recipients
  classified and left out of recipient figures (#4632, #4633, #4635), with
  real names such as "And Then There Were None" kept (#4716); proper nouns
  kept, and no capitals invented, in IRS text (#4624, #4703).
- **GS: facts without a profile.** A `facts_only` status (#4617), facts kept
  from a no-profile result (#4627), and a facts stage in the health ledger
  (#4604).
- **GS: websites and crawl.** The DuckDuckGo lane retired in three PRs (#4564,
  #4565, #4567); page listing and re-reading admit confirmed sites only
  (#4682); a site with an unjudged check stays held (#4687, #4696); the page
  fetch gives its places to funders with work (#4690); one crawl of funder
  sites at a time (#4704); a freshness sweep that re-reads stored pages when
  they are due, shipped STOPPED (#4706, #4710, #4711, #4718), in place of the
  quarterly requeue (#4712, #4713).
- **GS: federal data and operations.** The programs refresh reads SAM's bulk
  file (#4654) and only the whole file retires a listing (#4691–#4693, #4723);
  the awards refresh reports progress, saves its state and is continued after
  a deploy (#4655, #4688, #4689); `ops schedules` lists, records and switches
  Dagster's schedules (#4670, #4676, #4677); the marks seam and list steps in
  the daily report (#4664, #4717, #4721); a restore drill that takes a dump it
  used to refuse (#4694, #4697).
- **AG: four promotes, no hotfixes.** #3497 (12-21), #3561 and #3576 (12-23)
  and #3645 (12-26 evening, `accounts` migrations 0057 and 0058, in place of
  the 12-29 Tuesday promote).
- **AG: the card at signup** (AG#3263), **shipped OFF.** A new nonprofit can
  owe a card, is held at the free-month page, and gets its reminders and
  charge notices (most of #3613–#3636); `SIGNUP_REQUIRES_CARD` is the only switch
  (#3634). Turning it on is Nathan's word on the day. The Sunday mail rule was
  built and reverted inside the range (#3638, #3642).
- **AG: matching and search.** First-run matches from the mission statement
  (#3593); Match Analysis reads the funder's giving and none of our own scores
  (#3578, #3589, #3595, #3605); signed-out search filters by State and Cause (#3563); summary-only
  funders render from the stored rollups, with a keyed grant browse (#3488–#3492, #3494).
- **AG: Grant Studio.** A new draft makes no AI call and opens by asking for
  the first question (#3602, #3604, #3612); Pre-Flight QA is one click away,
  its checks named in plain English (#3586, #3608, #3609); prompts receive the
  funder's giving record (#3554).
- **AG: account, billing and gates.** Plan and renewal fixes (#3627, #3629,
  #3635, #3644); rate limits last their whole window (#3584); pop-ups open in
  the middle of the window (#3643); the Responsible AI page and privacy policy
  match the product (#3535, #3594, #3596); the local gate runs pytest on six
  workers (#3610, #3611).
- **OverSteward: over forty merges.** Sweeps that say when they are blind
  (#932, #935, #938, #946, #948, #971); the review loop's inputs and waits
  (#922, #923, #927, #953); dream-store safety (#924, #925, #950, #964); sync,
  worktree and bench ownership (#926, #930, #959, #962, #963, #968); dispatch
  cards and waits (#928, #931, #943, #949, #957, #967); drift read from the
  origin ref (#960, #961).

### Corrections to earlier sections

- §3.26 said AG's cutover to the Voyage matcher waited on "the 12-22
  promote". GS#4533, the armed reindex, has closed; AG#3466 and GS#4522
  remain open.
- §3.26's rows for the recall-canary threshold (GS#4542), the DuckDuckGo
  retirement (GS#4543), the dream timer (OS#866), the review wait (OS#864),
  the shared scratchpad (OS#737, OS#760) and the Standing Orders cap (OS#730)
  are all closed.
- The estate map's I-25 text and three capability rows said AG's own staging
  database was "on `staging` only until the next promote". It reached `main`
  on 12-21 with #3497; the map now says so (OS#889).

### Started, not landed

| Item | Where | State |
|---|---|---|
| Turning on the card at signup | AG#3263 | code live and off; turned on only on Nathan's word that day |
| Freshness sweep of stored pages | GS#4668 | live and STOPPED; needs a production dry run, then Nathan's word |
| Nightly state-vector parity row | GS#4646, PR #4727 | built and green, held for the next promote |
| A town inside a funder's name approving a site | GS#4705, PR #4730 | built and green, held for the next promote; the Haiku check of GiveFreely's unread sites (GS#2231) follows it |
| Reasons for a failed weekly authority step | GS#4709, PR #4732 | built and green, held for the next promote |
| Federal awards refresh | GS#4649 | a full run was in flight at the 12-26 promote |
| Matching text from facts | GS#4511 | code merged; issue open |
| Consultant help screenshots misroute on staging | AG#3499, AG#3566 | open; keeps Docs Refresh red after every promote |
| Railway stops reading `railway.toml` on 2027-01-01 | GS#4722 | GS's file only repeats Railway's defaults; check the first 2027 deploy |
| Estate-map coverage backlog | OS#785 | 35 AG and 135 GS modules claimed by no capability |
| Seam reads behind views | OS#505 | ruled; open |
| Restore drills on a timer | OS#823 | open |
| Correction pass, second half | OS#691 | open |

## §4 In flight

Active or partially-shipped items as of 2026-05-07.

| ID | What | Where | Status |
|---|---|---|---|
| H1-2 | Pipeline metrics on `/project-status` (cycle time, needs-input age, PR success rate, self-critique fire rate) | PR #13 base merged; full issue-creation→merge cycle time excluding `needs-input` stalls (needs timeline-event fetch) and self-critique fire rate (definition undecided) still open | partial |
| Drift check on AG | `research-drift-check` required status check on `main` for aigranthelper | Closed via AG #455 / #275 on 2026-05-07; first-ever green non-skipped run. Required gate now blocks divergent `_generated.py` PRs. | done |
| Dispatch retirement PR | `/dispatch` skill files + four `<repo>-dev` agent definitions still on disk despite in-session being default | Workflow content already migrated to `documentation/issue-to-pr-workflow.md` + `documentation/repos/*.md` (per the former architecture.md §5, 2026-05-02; deleted by OS#640). Cleanup PR pending. | in flight |

---

## §5 Next up — Horizon 1 residue + Horizon 2 promotion

Pulled from the August 2026 `MASTER_TODO.md` Active list (retired 2026-10-21, OS#614) and `TODO_BACKLOG.md` Horizon 2.

### H1 residue (cleanup)

- **Finish H1-2.** Add full issue-creation→merge cycle time to `/project-status` (timeline-event fetch); decide what self-critique fire rate counts as a "fire" and add it. Blocking criterion for declaring Horizon 1 "shipped."
- **Retire `/dispatch` skill on disk.** Remove `.claude/skills/dispatch/`, `.claude/skills/answer-flow/`, `.claude/skills/morning-digest/` (already retired in CLAUDE.md), and the four `.claude/agents/<repo>-dev.md` files. Update `registry.yaml` `agents_available` blocks. Companion to the in-session-default decision recorded in the cross-repo snapshot's §5 (pre-OS#640) + memory `feedback_in_session_not_dispatch.md`.

### H2 — Regression catalog + scoped governance tooling

- **H2-1 — Regression catalog.** Audit `feedback_*` memory entries (~30 today). Classify per-repo applicability. Emit `shared/agent-playbooks/common-pitfalls.md` (cross-repo) + `shared/agent-playbooks/{repo}-pitfalls.md` (per-repo). Wire each pickup-context briefing to its file. Turns scar tissue into pre-flight checks rather than memory-only knowledge. Highest leverage of any H2 item — every pickup session benefits.
- **H2-2 — `scripts/gather.py`.** Read-only state extraction. For each registry context: read `CLAUDE.md`, extract managed block, compute hash, emit JSON state snapshot. Pure read; no writes.
- **H2-3 — `scripts/diff.py`.** Pure comparison. Take gather snapshot + registry expectations, emit structured change list. Pure compute; no writes.
- **H2-4 — `/sync-status` skill.** Runs gather + diff; presents drift across contexts in human-readable form. Governance's equivalent of `/project-status`. No writes — visibility only.
- **H2-5 — Defer `sow.py`.** Forcing-function gate: hold until a concrete sync task lands that manual sync can't absorb. Avoid building the dangerous-by-construction tool until there's a real demand for it.

### Open Oversteward issues (carried as Horizon 2 candidates)

- **Issue #2 — `/dispatch v2: sweeper agent`.** Scheduled task that clears stuck `agent-in-progress` labels. **Re-evaluate scope**: with in-session pickup as default since 2026-05-06, the original failure mode (crashed background agents leaving stuck labels) is rarer. Either retire the issue, or rescope as a one-shot `/sweep-stuck-labels` skill called manually when a label is observed stale.
- **Issue #3 — `/drain <repo>` skill.** Iterates `ready-for-agent` queue. **Re-evaluate scope**: also predates the in-session default. The new equivalent is "Nathan opens a session and works the queue manually." If we want autopilot, the form should match the new posture (e.g., a session-pickup checklist, not a background drainer).

These two issues are the only open Oversteward GH issues; both predate the dispatch retirement and need a scope decision before implementation. Recommendation: **close-or-rescope pass** rather than a build pass.

---

## §6 Horizon 3 — Compounding capabilities (trigger-gated)

Listed in `TODO_BACKLOG.md`. Each is gated on a real-world trigger, not a date.

- **H3-1 — Governance sow bundle.** Build `sow.py` + `sweep.py` + `coordinator.py` together when H2-5 trigger fires. Safety gates already pinned in `documentation/sow-safety-gates.md`: managed-block-only writes, never touch `[oversteward:local]`, never touch `skip_sow: true`, never inject soul for `soul_in_local: true`, dirty-tree bail, no stacking, dry-run default, lockfile, `oversteward/sync-YYYY-MM-DD` branch pattern, JSONL audit trail.
- **H3-2 — Cross-pillar integration.** When a governance sync detects a rule change affecting a pickup-target repo, append a brief to that repo's pickup context. Closes the loop between governance and orchestration.
- **H3-3 — Analyst persona.** Build via `/create-persona` when triggered by a real Stocks or OpportunityMiner use case. Already drafted in IDEA_STORE notes; deployment slots reserved in registry.
- **H3-4 — Self-critique audit log.** Every self-critique gate result logged to `data/pipeline_history.jsonl`. Monthly review identifies regressions catalogued vs missed.
- **H3-5 — GH Actions scheduled governance sync.** Phase 3 automation — cron/Actions-triggered coordinator. Gated on H3-1 actually existing.

---

## §7 Known liabilities carried by OverSteward

From `estate-map.yaml` `liabilities:` — the rows OverSteward owns or shares ownership of.

| ID | Liability |
|---|---|
| H1-2 | Pipeline metrics on `/project-status` not yet fully shipped (cycle time + self-critique fire rate) |
| L-WD-1 | Windows + OneDrive worktree-husk fragility — fresh worktrees can register metadata without populating the checkout. Mitigated by playbook step 4 prune + step 6 viability probe; underlying race remains |
| L-DISP-1 | Branch-protection enforcement absent on private repos (GitHub Free tier). Discipline-only on 7 private repos |
| Phase 2 governance scripts stubbed since 2026-02-20 | Two months without implementation. Either build minimum-viable sow or formally retire the plan (H2-5 forces this question) |
| Partial dispatch metrics | See H1-2 row |

---

## §8 Shelved (parked in IDEA_STORE)

Captured in `IDEA_STORE.md` from gstack research and conversational drift. None on the roadmap; review quarterly. Highlights:

- PreToolUse hooks for managed-block edit warnings (gated on Phase 2 sow being live and managed blocks being effectively read-only).
- Repo mode detection (solo vs collaborative) influencing Chestertron proactiveness per-context.
- Cross-model adversarial review for critical PRs.
- QA skill with real Playwright browser (gated on aigranthelper deployment).
- Telemetry / event log expansion (gated on scale ≥20 repos or multiple users).
- Retro skill (gated on enough volume to justify automation).

---

## §9 Success criteria — what "done" looks like

### Governance pillar

- Nathan develops a skill in any context; it appears in all relevant contexts within one sync cycle.
- No `CLAUDE.md` managed block drifts more than one version behind the shared baseline.
- MacGregor's soul has never appeared in any non-MacGregor context.
- Weekly sync check runs without manual intervention (Phase 3).
- Nathan spends zero time hand-copying instructions between projects.

### Orchestration pillar

- Pickup cycle time (issue → merged PR, excluding `needs-input` stalls) holds at or below a known median.
- No `needs-input` issue sits more than 48 hours without Nathan seeing it (`/project-status` stale counter).
- Ready queue never starves — `/project-status` surfaces scoping candidates before zero-ready state.
- Self-critique catches regressions against documented past failure modes before PR open.
- Full pipeline state visible in one command, under 3 seconds.

---

## §10 Maintenance protocol

- Update §3 / §4 every time a horizon item lands.
- Update §5 when a new item promotes from backlog or an open issue gets a scope decision.
- Update §7 when an `estate-map.yaml` liability flips on or off.
- If §2-§3 grow past readable length, extract to a `documentation/changelog.md` and keep this doc thin.
- This doc is the single answer to "what are we trying to do, what's done, what's next?" If it can't answer that in under 60 seconds of reading, it's grown past its purpose — restructure rather than expand.

*Last updated: 2026-12-27 (promote-night reconciliation — §3.27 added: GS's ten promotes #4569–#4733, AG's four #3497–#3645 with the card at signup shipped off, and OverSteward's forty-odd fixes to its own sweeps, review loop and cards). Previously 2026-12-20 (dream-cycle reconciliation — §3.26 added: GS's Epic 1 matchmaker overhaul on staging and its five off-tempo promotes #4412–#4505, AG's staging database split, match-signal epic and Voyage arm with promote #3355 and hotfixes #3379/#3420, and OverSteward's north-star sweep, cards and registry declarations, the retired WSL export, liveness heartbeats and estate-map I-25/I-26). Previously 2026-12-12 (dream-cycle reconciliation — §3.25 added: GS's eleven promotes #4120–#4369 and hotfixes #4388/#4391, the closed Catholic giving chain GS#4357–#4362, AG's seven promotes #3101–#3302, and OverSteward's marketing-manager registration, Grokbot sweep and CRM estate-map rows). Previously 2026-11-25 (dream-cycle reconciliation — §3.24 added: GS's six promotes #3906–#4099 with the government ladder, the DC seed, the rebuilt BMF sync and funding-profile v7, AG's 11-19 promotes #3017 and #3021 and the 11-24 promote #3086 with county hubs, agency pages and billing hardening, and OverSteward's guard-lexer, sow, board-pagination and worktree-doctor fixes). Previously 2026-11-17 (dream-cycle reconciliation — §3.23 added: AG's crawl monitor, `/foundations/` and `/grants-for/` hubs and the Request Indexing experiment, the Monday 11-16 promotes GS #3887 and AG #2973, and the dream cycle's run lock, store health and correction pass). Previously 2026-11-10 (Tuesday promotion reconciliation — §3.22 added: the ci-red line (OS#657), GS promotes #3554–#3672 with the funding-authority views, AG promotes #2732 and #2825 with Consultant Builder shipped dark). Previously 2026-11-05 (early-November reconciliation — §3.21 added: AG's crawl-recovery promote #2656, GS's website consolidation and judge-only re-verify through promotes #3427, #3495 and #3520, the estate map replacing architecture.md, and Nathan's 11-04 express-word rule for GS promotes). Previously 2026-10-29 (late-October reconciliation — §3.20 added: AG's promotes #2535 and #2566 for the Pro trial, passes and consultants, GS's held-funder crawl and website-accuracy epic GS#3407, and OverSteward's GS promote-cadence guard). Previously 2026-10-22 (late-October reconciliation — §3.18 added: AG's signup-surge build and promote #2477, GS's claim-queue enrich drain and segment drains, the IRS keep-current fixes, and OverSteward's backup sweep going live; §3.19 added: the Railway breach, GS's funding-authority map, and the Estate Brief and intake split).*
