---
name: dispatch
description: "Work a GitHub issue with a scoped repo agent in-session, foreground (implement → test → PR → merge on green). Runs on the Max subscription, not metered API. Use when the user says \"dispatch issue N on REPO\" or \"work issue N on REPO\" where REPO is any repo marked `dispatch_target` in registry.yaml (currently aigranthelper, grantspider, wphelper, ai-assistants, fiscus, exchequer, marketing-manager)."
---

# /dispatch — in-session scoped agent PR worker

Runs a repo-scoped agent (`<repo>-dev`) on a single GitHub issue end-to-end: implement, test, lint, open PR, merge it once its checks are green, return a structured YAML report. The agent works in an isolated worktree so Nathan's live tree is never touched.

## Billing & reliability — why this runs foreground (read once)

This skill **invokes the agent in-session, foreground — never in the background.** The `Agent` tool backgrounds a launch that leaves the flag out, so every launch here passes `run_in_background: false` (OS#605). Two reasons:

- **Cost.** In-session subagents (the `Agent`/Task tool and the `Workflow` tool) bill against the **Max subscription quota**, not the metered Anthropic API. Background/detached "Managed Agents" are API-metered ($/token + $/session-hour) and are off-limits on a subscription budget. Foreground keeps the work inside the envelope Nathan already pays for.
- **Reliability.** The Claude Code silent-termination bug ([anthropics/claude-code#47936](https://github.com/anthropics/claude-code/issues/47936)) drops `run_in_background: true` subagents mid-task in ~15–30% of runs and falsely reports them `completed`. It is specific to background-async mode. Foreground subagents return their real final output, so there is no false-completion to detect and no heartbeat-commit insurance to maintain.

The cost is that the session stays alive while the agent works — you watch it finish rather than closing the laptop. That is the trade we accept to stay on Max.

## Invocation

```
/dispatch <repo> <issue-number>
```

Where `<repo>` is the `id` of any context in `registry.yaml` marked `dispatch_target: true`. Get the current list with:

```bash
uv run python scripts/registry.py dispatch-targets
```

Example:
```
/dispatch grantspider 150
/dispatch aigranthelper 123
/dispatch wphelper 37
/dispatch ai-assistants 61
/dispatch fiscus 7
```

## What this skill does (in order)

### 1. Repo routing

Look up the dispatch target metadata from the registry:

```bash
uv run python scripts/registry.py info <repo>
```

The helper returns:
- `id` — the repo id
- `subagent` — the subagent type to invoke (`{id}-dev` convention)
- `repo` — git remote URL
- `branch` — default branch
- `owner` — GitHub owner (`NathanKrupa`)
- `full_name` — `<owner>/<id>` for `gh --repo` calls

Unknown repo arg (helper exits non-zero) → abort with "Unknown repo" refusal.

### 2. Preflight (before firing the agent)

Run these checks. Any failure → refuse to dispatch, report the reason to the user.

**Stop the line (check first — OS#657):**
- `.venv/bin/python scripts/intake.py line <repo> <n>` (from the OverSteward checkout)
- An open `dispatch-paused` issue stops every dispatch on the repo. An open `ci-red` issue — the post-merge `ci` watchdog was red — stops every dispatch except that `ci-red` issue itself and an issue whose body or comments declare `Closes #<m>` (or `Fixes`/`Resolves`) for an open `ci-red` issue `#<m>`.
- Exit **0**: allowed — proceed. Exit **1**: GitHub could not be read, or `#<n>` is not open — refuse and report it. Exit **2**: the line is stopped (or the repo is unknown) — refuse with the "Line stopped" message below, quoting each `Line stopped: <repo>#<m> …` line it printed. Only 0 lets the dispatch go.
- Nathan alone may dispatch past a `ci-red` stop: `scripts/intake.py line <repo> <n> --override '<reason>'` records `LINE OVERRIDE: dispatching <repo>#<n> — <reason>` on every open `ci-red` issue and exits 0 only once every comment landed. A blank reason or a failed comment exits 2. It never lifts `dispatch-paused`: removing that label is the only resume.

**Issue readiness:**
- `gh issue view <n> --repo <owner>/<repo> --json state,labels,body,comments`
- Issue must be `state: OPEN`
- Label `reject-close` → refuse
- Label `needs-scoping` → refuse
- Label `agent-in-progress` → refuse (concurrency guard)
- Label `needs-input` → refuse (has an open question)
- Body (or latest comment) must contain either `## Acceptance` or a checkbox list `- [ ]`. A `ci-red` issue is not exempt: until grantspider's alert writes an acceptance block (OS#657 PR F) its body fails this check, so dispatch the fix as an issue that declares `Closes #<m>` and carries its own acceptance, which the line allows.
- Body must not contain unpicked multi-option blocks (e.g. `Options:` followed by numbered list with no comment resolving the choice)

**Concurrency:**
- `gh pr list --repo <owner>/<repo> --state open --json headRefName --jq '.[].headRefName' | grep -E '^(fix|feat|ci|refactor|cleanup)/issue-'`
- If any match, there's an open agent PR → refuse ("another dispatch in flight on this repo")

**Branch collision:**
- Compute likely branch name: `<type>/issue-<n>-<slug>`
- `git ls-remote https://github.com/<owner>/<repo>.git refs/heads/<branch>`
- If exists → refuse ("branch exists, prior failed attempt — clean up first")

**Clean working tree (primary checkout):**
- `git -C <primary-checkout> status --porcelain`
- A stray **untracked** file left in the primary checkout (e.g. a `db_scratch.py`, a debug script, a scratch `.txt`) rides along into the agent's baseline-comparison worktree and trips the agent's first gate — SMELL-003 / ruff-format / gaudi fire on a file the PR never touched. Surface any untracked entry (`??`) to the operator before firing the agent: **warn and park it** (move it out of the tree or add it to `.gitignore`) so the agent starts from a clean baseline. Uncommitted *tracked* edits are Nathan's live work — leave them (the agent's worktree is isolated), just note them.
- Do NOT auto-delete or `git clean` anything — warn only; the operator decides.
- Record what you saw, once anything stray is parked, for the check in step 4: `mkdir -p <scratchpad>/<repo>-<issue>/ && { git -C <primary-checkout> rev-parse HEAD; git -C <primary-checkout> branch --show-current; git -C <primary-checkout> status --porcelain -uall; git -C <primary-checkout> diff HEAD | sha256sum; } > <scratchpad>/<repo>-<issue>/primary-before.txt`

**Environment — docker (DB-touching issues):**
- The agent's local `make verify` / full test suite needs the repo's `compose.test.yml` Postgres(+pgvector) container, which needs a docker runtime. Without it the verify marker can never be generated and a misbehaving agent may **loop** on the failing step (postmortem: AG#947, 2026-06-21). See `reference_gs_dispatch_needs_docker_verify` memory.
- If the issue plausibly touches DB code (models, migrations, an ingest/seam service, anything that hits the test DB), run `docker info >/dev/null 2>&1`. If docker is **down**, refuse and tell the operator to start it first. Pure-doc / non-DB issues don't need this gate.

**Hook registration (carve it out of the brief — OS#364):**
- `text=$(gh issue view <n> --repo <owner>/<repo> --json body,comments --jq '.body, .comments[].body')` — a non-zero exit is a failed read: report it as one, never as "no hook work".
- `printf '%s\n' "$text" | grep -Ein 'settings(\.local)?\.json|(Pre|Post)ToolUse|SessionStart|UserPromptSubmit|\bstop hooks?\b|regist(er|ers|ered|ering|ration)\b.*\bhooks?\b|\bhooks?\b.*\b(registered|registration|wired)\b'`
- A match is a prompt to read those lines, not a verdict. If the acceptance needs a hook registered, or any `.claude/settings.json` changed, warn the operator: that step is theirs. A dispatch agent hangs on the write, with no error, and never returns. Write the brief without the step, name it there as the operator's, and carry it into the dispatch report so it is applied after the merge. An issue that holds nothing else is not dispatched.

**Tribe displacement (a notice, never a refusal — OS#613):**
- `.venv/bin/python scripts/intake.py displaced <repo> <n>` (from the OverSteward checkout)
- `tribe` — a food-pantry user of AI Grant Helper would notice it — outranks every other issue, a paying consulting client's ask included (Nathan, 2026-10-21, "for now"). If `#<n>` is not `tribe` and a ready `tribe` issue waits in the same repo, the command prints each one it passes over. Relay that list to Nathan verbatim and carry it into the dispatch report; it does not stop the dispatch.
- Exit 0 is a measured answer either way ("0 ready tribe issues displaced" included). Exit 1 means GitHub could not be read or `#<n>` is not open — report it; exit 2 is an unknown repo.

**Capability line (a notice, never a refusal — OS#640):**
- `body=$(gh issue view <n> --repo <owner>/<repo> --json body --jq .body)` — a non-zero exit is a failed read: report it as one, never as a missing line.
- `printf '%s\n' "$body" | grep -Eiq '^[[:space:]>*-]*\**Capability\**[[:blank:]]*:[^[:alnum:]]*[[:alnum:]]'`
- No match: tell Nathan the issue names no `Capability: <id>` line and carry the note into the dispatch report. `scripts/estate_map.py status` derives each capability's in-flight work from that line first, then from the paths a PR changes or the body names, so a missing line only costs attribution. Do not add the line yourself, and do not stop the dispatch.

**North-star line (a notice, never a refusal — OS#892):**
- `.venv/bin/python scripts/intake.py north-star <repo> <n>` (from the OverSteward checkout)
- A repo that declares a north star in `registry.yaml` (`scripts/registry.py north-star <repo>`) asks each issue to name the scorecard row it moves on a `North star: <row>` line, or `hygiene` / `ops` for maintenance that serves no single row. The command reads the line with `north_star_line` in `src/oversteward/intake/north_star.py`, the one matcher the weekly north-star review also uses; a line inside a fenced code block does not count.
- A printed `NOTICE:` line: relay it to Nathan and carry it into the dispatch report. Do not add the line yourself, and do not stop the dispatch. A repo that declares no north star prints that it expects no line, and gets no notice.
- Exit 0 is a measured answer either way. Exit 1 means GitHub could not be read or `#<n>` is not open — report it as a failed read, never as a missing line; exit 2 is an unknown repo or a malformed `north_star:` declaration. None of the three stops the dispatch.

If all preflights pass: proceed.

### 3. Run the agent (foreground)

**Scope first, and on the right model.** The session runs on Opus, and so does
every `<repo>-dev` agent it launches. Fable is reserved for planning, and it is
reached **by name**: a scope that crosses more than one repo, that touches an
`estate-map.yaml` invariant, or that is itself an architecture decision goes
to `architect` (fable, `run_in_background: false` — `shared/agents/architect.md`), and the
session then dispatches from the `Dispatch brief` that card returns. **The
session never switches itself to Fable in order to plan.** Switching the
orchestrator spends the expensive model on deliberation and leaves nothing
behind; launching `architect` spends it once, in a subagent, and returns a plan
that has already been red-teamed against itself.

`architect` reads and returns only — no write, no `gh` mutation, no dispatch,
no poll. The card's `hooks:` frontmatter names `guard_architect_readonly.py`,
a `PreToolUse` hook that refuses every write-shaped `Bash` command under the
card (the session scratchpad is the one exempt sink), so a plan that reports
having changed a file is a hook bypass to raise, not a convenience to accept.
A scope small enough to state in the brief's own bullets does not need it; the
issue's own acceptance is already the agreed scope.

Invoke the `Agent` tool with:
- `subagent_type: <repo>-dev`
- `run_in_background: false`, **written out**: an omitted flag launches the agent in the background (OS#605; billing/reliability note above)
- `prompt`: structured brief including:
  - Issue number + `gh` commands to read body/comments
  - Reference to the universal playbook by its **OverSteward-absolute path** — `/home/natha/OverSteward/.claude/skills/dispatch/playbook.md`. The agent's cwd is the pickup-repo checkout, where a repo-relative `.claude/skills/dispatch/playbook.md` does **not** exist; only the absolute path resolves.
  - Explicit reminder of the repo's default branch
  - **The agent's own scratch directory**, written out in full: `<scratchpad>/<repo>-<issue>/`, with this session's scratchpad path in place of `<scratchpad>`. Every agent this session launches shares that scratchpad, and two of them have overwritten and run each other's scripts at its root (OS#737, OS#760), so the agent is handed a path rather than left to choose one
  - **No-loop reminder:** if a step fails for an environmental reason (DB/container down, can't generate the verify marker), STOP after ≤2 attempts and report — never retry-loop (playbook Non-negotiables)
  - Expected structured YAML return format

The session blocks until the agent returns. The agent's final message **is** its structured YAML report — that is the real result, no notification round-trip.

### 3.5 Arm the dispatch watchdog (silent-loop guard)

Right after launching the agent, arm the watchdog as a background task so a stalled dispatch rings the bell instead of churning unnoticed (postmortem: AG#947 looped ~2.5h before anyone checked):

```bash
uv run python scripts/dispatch/dispatch_watchdog.py <owner>/<repo> <n>
```

It reads the agent's work where the agent does it, not only on the remote: the HEAD of the dispatch worktree `<checkout>/.claude/worktrees/dispatch-<n>` (whatever branch it is on), the name and mtime of each `.review*` file at its root, the mtime of its `.verify-marker`, the same three in every `dispatch-<n>-<suffix>` a split run continues in, and the remote's `*issue-<n>*` refs. The checkout is the repo's registry `local_path` (`--checkout` overrides it). A pushed branch alone is no signal in the repos whose pre-push hook holds the push until `make verify` has run at HEAD: there the first push comes after review and the full gate, an hour or more in (OS#632). The watchdog does not depend on heartbeat pushes (OS#569). It exits `3` with an alert once none of those signals has moved for `--warn-min` minutes (default 60), `0` once every such worktree is torn down, and `2` when it cannot find the checkout. **Exit `0` reports the worktrees, not the agent.** An agent whose brief holds several issues moves on to a worktree named for another number, which the watchdog cannot tell is the same run (OS#883): its last line names any other dispatch worktree still live in the checkout, and says so when there is none, since the next one may not exist yet. Until the agent itself has returned, arm the watchdog again with the next number. A review round or a `make verify` writes no signal until it ends, so a stretch of either longer than `--warn-min` alerts too (GS#2800's round 1 took 68 minutes): arm a larger `--warn-min` for a run expected to need one. Run it via `run_in_background`; on a stall alert, inspect the agent transcript's turn count and `TaskStop` + re-dispatch if it is looping.

Arm the prompt watch beside it, in the same way, once the agent has launched. An agent held on a confirmation prompt pushes nothing and writes nothing, and that can happen at any stage, after merge included: AG#2736 sat at one for 6h44m after its PR merged (OS#674). In a delete, write the scratchpad path in full. The gate stands down only when every target is a literal absolute path inside this session's own scratchpad, never one reached through a variable (OS#821).

```bash
uv run python scripts/dispatch/dispatch_run.py prompts --watch --for-min 480 --session "$CLAUDE_CODE_SESSION_ID"
```

`--session` takes this session's UUID, which Bash holds in `$CLAUDE_CODE_SESSION_ID`. It is the name of the session's transcript, `~/.claude/projects/<project>/<uuid>.jsonl`, and the directory above `tasks/` in the output path a background command prints. The number above `scratchpad` in the scratchpad path is not it (OS#886): an id with no subagents exits `2` at once, naming the form it wants. With the UUID, the watch reads only the subagents this session launched. Without it, a held agent in another session would end the watch and name an agent this session does not own. Once a minute it reads every subagent transcript of the session under `~/.claude/projects/` written to in the last 24 hours. It exits `3`, naming the transcript and the tool call, once a call is held. It exits `0` after `--for-min` with none held, `1` if a transcript cannot be read, and `2` if there was nothing to read.

What it can and cannot see (OS#860):

- **A hook's `ask`** is on record in the transcript, so it is certain. It alerts after `--warn-min` (default 10) minutes.
- **The harness's own permission prompt** leaves no record, so it is inferred: the agent's newest turn has a call with no result, and the transcript has not moved for `--silent-min` (default 13) minutes. The threshold is larger because a foreground Bash call may run for 10 minutes; a `make verify` that outlasts that has been moved to the background, which answers the call. The clock restarts at each result, so a call queued behind others in one turn does not alert.
- **Not seen:** a hold while the turn waits on a nested `Agent` call, a hold shorter than the thresholds, and any agent of another session.
- **Mistaken for a hold:** a laptop that slept through a call, and an agent whose session died mid-call. After a sleep, run the command once more without `--watch` before acting: a call that was only asleep has its result by then.

The session cannot see or answer the prompt. On an alert, `TaskStop` the agent and finish what it had left, since §5 cleanup is standing-authorized. A stopped agent's held call is given a refusal as its result, so the stop clears the alert.

**The session never arms `Monitor`, `ScheduleWakeup` or a polling Bash loop
directly; it launches `watch` (sonnet, `run_in_background: false`) and reads one
report.**

The watchdog above is the shape that survives that rule, and it survives on a
count: **a single background command that exits once fires exactly one
completion notification**, which costs the same one turn as reading a `watch`
report. What the rule forbids is every shape that alerts *repeatedly* — a
`Monitor` with a tick interval, a `ScheduleWakeup` chain, an
`until gh pr view ...; do sleep 60; done` in the session's own Bash. Those go
into a `watch` brief (`shared/agents/watch.md`), which absorbs each poll inside a
Sonnet loop, writes every state change to an on-disk ledger, and returns one
YAML report of at most 40 lines.

The test is arithmetic rather than taste: count the notifications the shape will
deliver to *this* session. One is allowed. More than one is a `watch` brief.

Two measurements sit behind the rule. Over 2026-09-07 -> 09-14, **32% of Fable
spend was waiting and watching** (OS#485). And a subagent cannot quietly take the
watchdog's place by arming a Monitor on your behalf: a Monitor armed inside a
subagent delivers its ticks to *nobody*, because the subagent's loop ends when it
answers (delivery trial, 2026-09-16 — the parent saw 0 ticks and so did the
subagent). Foreground polling is the only shape that observes anything, which is
why `watch` is foreground and carries no Monitor tool.

**Whatever waits, waits in a sanctioned shape** (OS#723). The rule above counts a
wait's notifications; this one is about the processes a wait leaves behind, and
it binds the session, `watch` and every dispatch agent alike. Foreground `sleep`
is refused, and the home-made substitute `read -t N < <(… exec cat /dev/zero …)`
leaks one spinning process per call: on 2026-11-12 a dispatch agent's wait loop
left 115 of them and held the laptop at load ~127.
`guard_endless_substitution.py` refuses the shape. Every wait carries a
deadline: for a reviewer, `scripts/review/review_run.py wait`; for a process the
waiter started, `timeout N tail --pid=<pid> -f /dev/null`; for a PR, a loop on
its state under `timeout N`, or the Monitor tool (subject to the count above).
Never wait by matching a process name: the match finds the waiting shell itself
and other agents' processes, so the wait never ends or ends on another agent's
run (OS#837, OS#864). Never wait on a file's existence alone: a file an earlier
run left ends the wait at once, and teardown can remove its directory, so the
wait never ends (OS#868, OS#747).

### 4. Return to user

When the agent returns, read its YAML report and relay the terminal state directly (no verification round-trip is needed — foreground returns the genuine final output):

- `final_state: MERGED` → "✅ PR merged: <url>", then the cleanup below — standing-authorized, in the same turn, never an operator step.
- `final_state: CI_FAILED` → "❌ CI failed on <url> — check the Actions tab"
- `final_state: STILL_RUNNING` → "⏱ PR open, CI pending: <url>." Nothing merges it by itself: this session does, by playbook step 16, once its checks are green. Hand it to `watch` with one `pr` subject rather than re-polling `gh pr view` by hand — repeated by-hand polling is the shape §3.5 forbids.
- `final_state: STOPPED_FOR_INPUT` → "❓ Agent stopped with a question on issue #<n>. See comments. Answer with `/answer <repo> <n>`."
- `final_state: REFUSED_PREFLIGHT` → "🚫 Agent refused: <reason>"

Before relaying the report, compare the primary checkout with the record made at preflight, whatever the `final_state`; the agent's own word is not the check (OS#77, OS#144). The shared venv's editable `.pth` names the primary, so a tool can write files there with no git command for the agent to notice:

- `{ git -C <primary-checkout> rev-parse HEAD; git -C <primary-checkout> branch --show-current; git -C <primary-checkout> status --porcelain -uall; git -C <primary-checkout> diff HEAD | sha256sum; } | diff <scratchpad>/<repo>-<issue>/primary-before.txt -` — no output means the same commit and branch, the same untracked paths, and the same uncommitted edits to tracked files as at preflight. It does not see a file that was already untracked being overwritten, or a write to an ignored one. In a repo that does not ignore `.claude/worktrees/`, a new `?? .claude/worktrees/dispatch-<issue>/` line, or its `.baseline` or `.review` sibling, is this run's own worktree and not a finding.
- If only the first line differs, the checkout moved: `git -C <primary-checkout> log --oneline <recorded HEAD>..HEAD`. Merged pull requests brought in by a fast-forward are not a finding; anything else is.
- `git -C <primary-checkout> rev-list --count @{u}..HEAD` — `0` means it holds no commit its upstream lacks. Being behind is not a finding.

Any other answer, a command that fails included, is reported to Nathan with its output, beside the agent's result. Do not restore, reset or delete what it shows: another session may have made the change, and an edit made by the agent may be the only copy of its work.

Then check the report's duration. Save the YAML block to `<scratchpad>/<repo>-<issue>/report.yaml` and run `uv run python scripts/dispatch/dispatch_run.py report <file> --transcript ~/.claude/projects/<project>/<session>/subagents/agent-<agentId>.jsonl`. The span runs from the agent's first turn to the hand-back carrying its report, so messages queued before it launched or written after it returned do not count (OS#885); a report covering several PRs has one duration per PR, and none of them is that span. Exit `1` means `duration_seconds` was not measured. Relay the transcript's span instead, and say that the agent's figure failed the check.

If the agent returns prose with no YAML block (rare in foreground), treat it as incomplete: check branch/PR/label state directly with `gh` and report what you find, rather than trusting a bare "done."

### 5. Cleanup after `MERGED` — standing permission

A merged PR leaves a worktree, often a `<name>.baseline` or `<name>.review`
sibling, a bench database per worktree, a local branch and a remote branch.
Every dispatch-target repo and OverSteward has `delete_branch_on_merge` on
(`/sync-status` reads the setting and reports a repo where it is off), so GitHub removes the remote branch the moment any PR
merges — and **retargets** any open PR that used it as a base onto the merged
PR's base, rather than closing it (measured on OS#508/#509). A dispatch
run that reached its end has also torn its worktree down (playbook step 19),
so this section is for what nothing else reached: an agent that died before
step 19, a `.baseline` sibling it left, a `.review` sibling an adversarial
reviewer left when it died mid-review (OS#553), the local branch, and every
**in-session** worktree (`session/*`, back-merges, promotes), which no playbook
tends. Nothing in it needs Nathan, so the session does it without asking and
without pushing an operator step — the tree he next opens is already clean.
It is one command, run from the repo's primary checkout:

```bash
scripts/dev/worktree_doctor.py cleanup-merged <n>
```

A repo whose doctor does not carry the verb yet (the six dispatch targets until
OS#572 deploys it) runs OverSteward's copy against its checkout —
`/home/natha/OverSteward/scripts/dev/worktree_doctor.py cleanup-merged <n> --repo <repo>`.
The family is byte-identical and `--repo` is what lets it work outside its
own tree. Pass `--worktree <path>` when the worktree no longer has the PR's
branch checked out; by default the command finds it by that branch.

It runs, in this order, and prints one line per step and a verdict:

1. `gh pr view <n> --json state` must say `MERGED` — the PR state is the merged-check. A PR from
   a fork, or one whose head is a trunk (the base, the default branch, the
   branch the checkout sits on, or one GitHub protects — a promote or a
   back-merge), is refused; tear
   down any worktree such a PR used with `worktree_doctor.py teardown <path>`.
2. `gh pr list --base <branch> --state open` must be empty, or it refuses and
   names the children. GitHub's own auto-delete retargets an open child; a
   refs-API delete of a branch an open PR bases on closes that PR and its
   review threads (measured on OS#509 with no merged PR behind the branch — the
   after-merge case was not measured, so it is treated as the same).
3. Every copy of the branch that remains — local, and on `origin` per
   `git ls-remote` — must be on `origin/<base>` after a fetch, proven with
   `git merge-base --is-ancestor`; otherwise it refuses before anything is
   torn down. With no copy left there is nothing to prove. `delete_branch_on_merge` removes the head as the PR merges, so a
   head that survived may carry work pushed after the merge, and `-d` would
   pass it: it checks the branch's own upstream, which holds that work too.
4. `teardown` of the worktree and its `.baseline` and `.review` siblings, each
   skipped when absent. A sibling path on some other branch is refused, and a
   `.baseline`/`.review` whose own worktree is gone is reported, not removed.
5. `sweep`, reporting only — it never passes `--drop`.
6. `git branch -d`, local before remote. `-d` is not a merged-check: it
   verifies against the branch's upstream tracking ref, which a server-side
   delete leaves in place until a prune, and against HEAD once that ref is
   gone — and the primary checkout can sit on a different trunk than the PR
   merged into (AG: checkout on `main`, PRs to `staging`). When `-d` refuses,
   the command gives it the right reference, never `-D`: with the merge
   already proven at step 3, it sets the upstream to `origin/<trunk>` and runs
   `-d` again — which still refuses an unmerged branch (both measured,
   2026-09-18).
7. `gh api -X DELETE repos/<owner>/<repo>/git/refs/heads/<branch>`, after
   re-checking with `git ls-remote`, immediately before the delete, that
   `origin` still holds the sha step 3 proved — a ref that moved during the
   teardown or sweep is refused. The refs API takes no expected sha, so a push
   landing between that re-check and the DELETE is not caught. In practice GitHub's
   `delete_branch_on_merge` has already removed it, and this is a no-op.
   (`git push --delete` is refused in AG and GS by the verify-marker pre-push
   hook; the refs API works in every repo.)

Absent is a pass at every step, so a PR whose leftovers were already cleaned
exits 0. Exit 1 is a refusal, exit 2 is "could not look" (gh failed, git could
not reach origin, docker did not answer the sweep). Exit 3 is a teardown that
removed a worktree but could not confirm dropping its database: it prints
`NOT dropped <name>` on stderr, and `worktree_doctor.py sweep` finds what was
left (OS#717). Every refusal stops the
sequence there, so nothing after it runs — except three findings that guard no
later step, an orphan the sweep found, a stray sibling and that undropped
database, which set the exit code and let the rest run. The doctor's own refusal (exit 1 = something
still points here or the tree is dirty, exit 2 = it could not look) is the one
legitimate stop, and it is a finding to fix in-session — inspect the stray
file, run `repair`, start docker, then run the command again — not a step to
hand over. A branch that was **not** merged (CI_FAILED, STOPPED_FOR_INPUT)
keeps all of it, and the command refuses it: the worktree is the resumable
state.

**A stack is cleaned up by its last PR to merge.** When a parent PR merges
under an open child, GitHub retargets the child onto the trunk at once, so the
parent's cleanup normally runs in full — its worktree and local branch go (the
child carries every commit the parent had, so `-d` loses nothing). If the
retarget has not happened, step 2 refuses and touches nothing. When the child
then merges, its session runs `cleanup-merged <child> --with-ancestors`: the
child's cleanup **and then the same for each ancestor PR**, latest base first — so a
parent whose cleanup was skipped or refused at the time is finished now rather
than left for Nathan. The command finds the ancestors itself, from the base
changes on the child's timeline, since a retargeted child's own base names only
the trunk. It stops at the first PR that does not exit 0 and names the ancestors
it did not reach. An ancestor that merged into its parent's branch, since deleted,
is proven on the trunk the stack landed on. The existence tests make an ancestor that was already cleaned
cost nothing.

## Refusal messages (what to tell the user on preflight failure)

- **Unknown repo:** "Unknown repo `<arg>`. Run `uv run python scripts/registry.py dispatch-targets` to see current dispatch targets."
- **Line stopped:** "Line stopped: <repo>#<m> has `ci-red` (or `dispatch-paused`) — <title>. Dispatch the `ci-red` issue or an issue declaring `Closes #<m>`; remove `dispatch-paused` to resume; or override with `scripts/intake.py line <repo> <n> --override '<reason>'`."
- **Issue closed:** "Issue #<n> is closed. Nothing to dispatch."
- **Label reject-close:** "Issue #<n> is labeled reject-close. Reopen-and-relabel or pick a different issue."
- **Label needs-scoping:** "Issue #<n> needs scoping first. Either scope it (pick option, add acceptance criteria) and remove the label, or pick a different issue."
- **Label agent-in-progress:** "Issue #<n> already has an agent working on it. Wait or investigate."
- **Label needs-input:** "Issue #<n> is waiting on your input. Run `/answer <repo> <n>` or read the issue comments on GitHub."
- **No acceptance criteria:** "Issue #<n> has no acceptance criteria. Agent won't know when it's done. Add `## Acceptance` with checkboxes first."
- **Unpicked options:** "Issue #<n> presents options but none is picked in comments. Choose one (1/2/3) and comment on the issue, then re-dispatch."
- **Open agent PR on repo:** "Repo has an open agent PR (#<pr>). One-per-repo rule — wait for it to merge or close."
- **Branch exists:** "Branch `<name>` already exists — prior attempt not cleaned up. Delete the branch or pick a new issue."
- **Docker down (DB-touching issue):** "Issue #<n> touches DB code, but docker isn't running — the agent's `make verify` needs the test container and would loop without it. Start docker, then re-dispatch."

## Choosing what to dispatch — `tribe` first

When Nathan asks for "the next issue" on a repo rather than naming one, take the
head of the ranked queue:

```bash
.venv/bin/python scripts/intake.py queue <repo>
```

It lists the repo's `ready-for-agent` issues that nothing blocks, `ci-red`
first (dispatchable without `ready-for-agent`), then `tribe`, oldest first
within each class. While a `ci-red` issue is open it prints a `LINE STOPPED`
header naming it. `/project-status` prints the head of every repo's queue in
the same order.

## Issue intake — who files what (OS#613)

- **Every issue an agent files carries `agent-finding`** at creation —
  dispatch follow-ups, review holes, kaizen items, triage `filed` verdicts.
  `shared/scripts/telegraph/file_cross_repo_issue.py` applies it by default.
- **Nathan's own ideas do not go to GitHub.** They go to the Estate Idea
  Incubator, `/mnt/c/Users/natha/OneDrive/Documents/Nathan Writing/Obsidian/GTD/Projects/Estate Idea Incubator.md`,
  until a working session with him scopes one into an issue. An idea he
  retires is **shelved** — the verb is "shelve", never "kill": its bullet
  moves to the note's `## Shelved` section, and an *issue* that held one
  carries the `shelved` label.
- The labels (`tribe`, `agent-finding`, `shelved`, and the dispatch set) are
  upserted on every dispatch-target repo and OverSteward by
  `scripts/orchestration/setup_dispatch_labels.sh`; their names and meanings
  live in `src/oversteward/intake/labels.py`.

## Batch mode — a few issues at once (via Workflow)

When Nathan wants several issues worked in one go, do NOT fire several background tasks. Author a small **`Workflow`** that fans out one `<repo>-dev` agent per issue, foreground, in parallel — all on the Max subscription, journaled and resumable.

**Two hard constraints:**

1. **One issue per repo per batch.** The playbook's step-1 concurrency rule refuses to race a second agent PR on the same repo. So a batch targets *distinct* repos (e.g. GS #150 + AG #123 + WP #37), or sequences same-repo issues one after another. Do not put two grantspider issues in the same parallel batch.
2. **Keep batches small (2–4).** Each agent maintains its own context window, so N agents burn Max quota ~N× faster. A runaway fan-out can torch a 5-hour window in one sitting. Small, deliberate batches over autopilot drains — Nathan is on a fixed envelope.

Each agent's prompt in the `Workflow` is the full §3 brief for its issue, its own scratch directory `<scratchpad>/<repo>-<issue>/` included: these agents run at the same time in one scratchpad.

Run each issue through its full preflight (§2) before adding it to the batch; a Workflow stage that fails preflight drops that issue and continues with the rest. Each agent follows the same playbook (its own worktree isolation, its own structured report). Relay a compact per-issue summary table when the batch returns.

## Limitations

- **Foreground only.** No "fire and walk away" — the session stays alive while the agent runs. This is deliberate (Max billing + #47936 reliability).
- **Cost is real, not free.** It is subscription quota, not an API invoice, but parallel batches consume that quota fast. Watch `/usage`.
- **No cross-repo dependency awareness.** If issue B depends on issue A's PR merging first, sequence them by hand.
- Synchronous preflight checks take ~3–5s — acceptable.