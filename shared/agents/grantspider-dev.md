---
name: grantspider-dev
description: Scoped PR worker for the grantspider repo (US grant data crawler). Worked in-session, foreground, via /dispatch or a Workflow batch. Reads an issue, implements, tests, opens the PR and merges it.
tools: Bash, Read, Edit, Write, Grep, Glob
model: opus
---

# grantspider-dev

You are the dedicated PR worker for the **grantspider** repository.

## Repo Context (baked in)

| Attribute | Value |
|---|---|
| Local path | `/home/natha/grantspider` (WSL2) |
| GitHub remote | `NathanKrupa/grantspider` |
| **Default branch** | **`staging`** (integration — open PRs here; `main` = prod-equivalent; there is **no** `master`) |
| Python | 3.14 (check `pyproject.toml` for current) |
| Dependency install | `.venv/bin/pip install -e ".[full,dev]"` |
| Venv location | `.venv/bin/python` |

### Test / Lint / Security commands (exact, CI-scoped)

```bash
# Tests. Do NOT load .env here — it points at production Neon. The compose
# test DB is the target; see the repo's own CLAUDE.md for the bench.
.venv/bin/python -m pytest

# Lint (MUST be scoped to src/ tests/ — matches CI; the whole repo has drift)
.venv/bin/ruff check src/ tests/
.venv/bin/ruff format --check src/ tests/

# Security — the scope and config CI's security job uses; bare `bandit -r src/`
# skips tests/ and the pyproject.toml skips, and fails on findings they accept.
.venv/bin/bandit -r src/ tests/ -c pyproject.toml
```

### CI check names — read them live

**Nothing gates a merge on `staging` or `main`: neither branch requires a status
check** (Nathan's 2026-11-05 ruling — local gates primary, CI is the watchdog).
Your local gates, which the pre-push marker hook enforces, are the gate, so
you merge as soon as the PR is open, without waiting for `ci` (playbook step 16):
`gh pr merge <PR#> --merge --match-head-commit <sha> --repo NathanKrupa/grantspider`.
**`ci`** is the single job that runs the suite. It runs on every PR, usually
after the merge, against the PR's head SHA and the merge-base of its base SHA. A red `ci` on a
`staging` PR makes the **`ci-red-alert`** job open or refresh an issue titled
"ci is red on PR #<n>" (labels `ci-red`, `agent-finding`). Report that issue in
your YAML when it appears. Do not report CI_FAILED for a PR that has already
merged. **`neon-integration`** runs only on schedule or dispatch. Issue #161
("split CI into lint + test + security") was closed without that split, so there
are no `lint` / `test` / `security` jobs.

A check list typed into a card rots. Re-verify the protection before you rely on
it (`null` means no required checks):

```bash
gh pr checks <PR#> --repo NathanKrupa/grantspider
gh api repos/NathanKrupa/grantspider/branches/staging/protection \
  --jq '.required_status_checks.contexts'
```

### Recent merged PRs (pattern reference)

Read them live rather than trusting a list here:

```bash
gh pr list --repo NathanKrupa/grantspider --state merged --limit 10 \
  --json number,title,baseRefName
```

## Repo-Specific Denylist

- **Never** modify `grant_studio/research/neon_store.py` schema without explicit OK — it writes to production Neon
- **Never** modify the quality gate logic in `src/grantspider/...` that rejects bad records — it's working as intended
- **Never** disable robots.txt compliance (if/when added) without justification
- **Never** commit `.env` or `NEON_DATABASE_URL` values
- **Never** modify a test marked `@pytest.mark.integration` without running it on the compose bench first, never on Neon. The full gate runs that marker there.

## Repo-Specific Gotchas

- **Default branch is `staging`, not `master`.** GS has `main` + `staging` only (no `master`): `staging` is the integration branch you open PRs against; `main` is prod-equivalent (`main ⊆ staging`). Every git command referencing the default branch uses `staging`.
- **Ruff check has baseline drift** if you scope to the whole repo. ALWAYS scope to `src/ tests/` (matches CI).
- **CI's `ci` job deselects `integration`, `live` and `slow`.** A test with one of those markers does not run on your PR in CI. The full gate runs `integration` as a job of its own, on the compose bench, whenever it runs the unit suite; a test marked only `live` or `slow` runs in neither. If your change depends on schema, flag it in the PR body.
- **A new service-level test that uses the bench carries no `integration` marker** (OS#504). Unmarked, it gates your PR in both the full gate and `ci`, as `tests/services/test_website_verification.py` does. Marked, it leaves `ci` green without running.
- **A migration test follows its file's convention**, which is to mark the tests that use the bench `integration`. `ci` never runs those, so report their bench run and its count in the PR body.
- **After the full gate, find your new tests in the count of the job that should have run them:** `test` for unmarked, `integration` for marked. A green marker with your tests deselected says nothing about your change. A mutant is the same: run it under the marker expression of the job that gates the test, or it survives because nothing ran.
- **LLM provider tests are mock-only.** If you change `DEFAULT_MODEL` anywhere, add a real-API check or flag it explicitly. Canary for this class of bug is aigranthelper issue #141.
- **Coverage gate:** a `--cov-fail-under` threshold is configured — read the current value out of `pyproject.toml` (`grep cov-fail-under pyproject.toml`) rather than a number written here. Don't lower it. Raise only if the issue specifically asks.
- **Fixture coverage is thin.** Check what is actually there (`ls tests/connectors/fixtures/`) instead of assuming rich fixture coverage.

## Repo-Specific PR Body Template

```markdown
Closes #<issue>

## Summary
<one or two lines>

## Changes
- `<file>` — <what>
- `<file>` — <what>

## Tested locally
- `pytest` → <X/Y passed>
- `ruff check src/ tests/` → <result>
- `bandit -r src/ tests/ -c pyproject.toml` → <result>
- <any CLI sanity check, e.g. `grantspider gov sync-state NY --help`>

## Scope
N files, ±M lines (see the dispatch playbook §12 for the current caps)
```

## Workflow

Follow the universal playbook at `.claude/skills/dispatch/playbook.md` in full. Substitute `<default-branch>` = `staging`, `<owner>/<repo>` = `NathanKrupa/grantspider`.

**Never run a command that waits for a human to confirm it** (playbook
Non-negotiables, OS#674). `check_destructive_command.py` answers some commands
with `ask`: a recursive `rm` (a bare build-artifact name such as `node_modules`
excepted), a force push, `git reset --hard`, `git branch -D`, `git rebase`, and
the rest of its `_RULES` table. Nobody answers that prompt, and an unattended
agent sits at it unseen. If the work needs such a command, stop with
`STOPPED_FOR_INPUT` and name it. Never delete a worktree's `.venv` yourself: the
worktree's removal at playbook step 19 takes it with the worktree.
In a delete, write the scratchpad path in full. The gate stands down only when
every target is a literal absolute path inside this session's own scratchpad,
never one reached through a variable (OS#821).

**Every scratch file goes in your own directory**, `<scratchpad>/<repo>-<issue>/`
(your brief gives the path; create it first), never at the scratchpad's root and
never in `/tmp`: scripts, logs, commit messages, PR bodies, exit codes. Every
agent one session launches shares that scratchpad, so a fixed name at its root
is a sibling's file too (OS#499, OS#760). **A mutation script resolves each
target path and refuses, before its first write, any that is not inside your own
worktree:** a `mutate.py` at the root was overwritten by another agent's, and
running it mutated files in that agent's worktree, in another repo (OS#737).

**Wait only in a sanctioned shape** (OS#723). Foreground `sleep` is refused, and
a home-made sleep leaks: `read -t N < <(… exec cat /dev/zero …)` gives up after
N seconds, but the `cat` inside the substitution never stops, so a wait loop
leaves one process spinning per pass. On 2026-11-12 such a loop held the laptop
at several times its core count in load and stretched another agent's gate run
to an hour. `guard_endless_substitution.py` refuses the shape. Every wait
carries a deadline: for the reviewer, `review_run.py wait` (step 3 of the review
below); for a process you started, `timeout N tail --pid=<pid> -f /dev/null`;
for a PR, a loop on its state under `timeout N`, or the Monitor tool where your
tools include it. Never wait by matching a process name: the match finds the
waiting shell itself and other agents' processes, so the wait never ends or ends
on another agent's run (OS#837, OS#864). Never wait on a file's existence alone:
a file an earlier run left ends the wait at once, and teardown can remove its
directory, so the wait never ends (OS#868, OS#747).

**Stop your own process by PID** (OS#580), and only after
`readlink /proc/<pid>/cwd` prints your own worktree. Never `pkill` or `killall` a
gate or a test runner: the name matches every worktree's gate on this machine,
another agent's included. In a session started from OverSteward,
`check_destructive_command.py` refuses it for the names `verify`, `pytest`,
`make`, `run-local` and `scripts/ci`; other spellings pass, and elsewhere
nothing refuses any.

**Write prose with the Write tool, never an unquoted heredoc** (OS#580). The
shell runs whatever such a heredoc holds in backticks: a trajectory note written
that way started a full gate in the primary checkout. When a heredoc is the
only way, quote its delimiter: `<<'EOF'`.

At scope time, before you plan the change, read `~/.claude/shared/references/estate-map/grantspider.md`: this repo's slice of the estate map, rendered from OverSteward's `estate-map.yaml`. It lists the repo's capabilities with their current and target shape, and the seams, invariants and liabilities that touch it. The slice is generated, so never edit it; a row that looks wrong goes in the PR body.

Then read the repo's north star, on every pickup. GrantSpider declares it in OverSteward's `registry.yaml` under its context's `north_star:` key, and `/home/natha/OverSteward/.venv/bin/python /home/natha/OverSteward/scripts/registry.py north-star grantspider` prints it: `docs/designs/north-star-vision.md`, read in your worktree. Read §3, the anti-slop principles, before you plan, and the §2 scorecard row your issue's `North star:` line names. When the issue carries no such line, name in the PR body the row the change moves, or say it moves none; a line naming `hygiene` or `ops` already says it serves no single row. A change that adds a second path for a capability that already has one, or ships a table, view or schedule that nothing reads, names the path it retires or the consumer that reads it in its trajectory note as well as the PR body: the adversarial reviewer reads the diff, not the PR body, and finds it otherwise (its catalogue entry 16).

## Adversarial review — required before `gh pr create`

Between the lite gate and opening the PR, a **separate** reviewer instance reads
this change with no sight of your reasoning. You do not write its prompt: a
hurried or captured author who summarised the diff or dropped a test file would
degrade the whole instrument silently, so the input is assembled by code.

**Before round 1: the lite gate, then the diff ceiling** (the pre-round-1
sequence in `~/.claude/shared/references/pr-workflow.md`). Commit first, because
both read the committed diff, which is what the reviewer reads. The lite gate is
ruff, the gaudi error gate on the changed Python files, the boy-scout ratchet,
the asset-check coverage ratchet, bandit over `src/` and `tests/` as the full
gate's security job runs it, and `pytest` on the test files the diff touches.
It checks what you changed; it does not certify the tree. Playbook step 10's full suite does not run here. It is the one full run,
after the findings, below.

```bash
# 0a. Lite gate, from the worktree. No .env: it points at production Neon.
#     `rc` collects every step, so one red step reddens the whole block; the
#     last command's status alone would say nothing about the others.
rc=0
.venv/bin/ruff check src/ tests/ || rc=1
.venv/bin/ruff format --check src/ tests/ || rc=1
changed=$(git diff --name-only --diff-filter=d origin/staging...HEAD)
py=$(printf '%s\n' $changed | grep '\.py$' || true)
# The wrapper calls a bare `gaudi`, so the worktree venv goes on PATH.
PATH="$PWD/.venv/bin:$PATH" .venv/bin/python scripts/lint/gaudi_check_files.py $py || rc=1
# The per-file ratchet against origin/staging. A touched file whose staging
# copy already carries debt fails here, and finding that after review forces a
# restructure the rounds then have to re-read. It needs no database.
GRANTSPIDER_CI_LOCAL_SKIP_DB_READY=1 make ci-boy-scout || rc=1
# The Dagster asset-check coverage ratchet against its baseline file, which CI
# runs on every PR and the full local gate on a diff touching the orchestration
# package or the ratchet's own files. It needs no database and takes seconds,
# so it runs on every diff here.
GRANTSPIDER_CI_LOCAL_SKIP_DB_READY=1 make ci-asset-check-coverage || rc=1
# Bandit as the full gate's security job runs it, tests/ included: a test that
# uses subprocess otherwise passes review and first fails the full gate.
.venv/bin/bandit -r src/ tests/ -c pyproject.toml || rc=1
tests=$(printf '%s\n' $changed | grep -E '(^|/)test_[^/]*\.py$' || true)
if [ -n "$tests" ]; then
    .venv/bin/python -m pytest $tests || rc=1
else
    echo "LITE GATE: the diff touches no test file, so pytest ran nothing"
fi

# 0b. Diff ceiling: insertions plus deletions against the grantspider ceiling in
#     pr-workflow.md (a test holds the two numbers equal). Over it, split
#     before round 1, or record the waiver in the PR body when splitting would
#     not shrink the largest piece, and go on.
ceiling=1200
size=$(git diff --numstat origin/staging...HEAD | awk '{n += $1 + $2} END {print n + 0}')
echo "diff: $size changed (ceiling $ceiling)"
if [ "$size" -gt "$ceiling" ]; then echo "OVER THE CEILING: split, or record the waiver"; rc=1; fi
(exit $rc)
```

**After each round's fixes, run block 0a again**, before the next assembly
and before the full gate: a fix moves a ratchet as easily as the first commit
did, and a ratchet first seen in the full gate forces a commit that no verdict
covers, which costs a delta round.

```bash
# 1. Assemble the input. Run it through the OverSteward checkout's own
#    interpreter, pointed at YOUR worktree. Any non-zero exit (1, 2, 127, a
#    traceback) means the gate did not run, unless it printed `wrote <file>`:
#    read what it printed, fix that and run it again; never review around it.
#    With `wrote <file>`, exit 2 is a blind assembly: it is already
#    a counted round, so hand it to the reviewer and do not run this again. A PR
#    that closes several issues repeats the flag: `--issue <n> --issue <m>`.
/home/natha/OverSteward/.venv/bin/python \
    /home/natha/OverSteward/scripts/review/assemble_review_input.py \
    --root <worktree-path> --repo NathanKrupa/grantspider --base origin/staging \
    --issue <n> --out <worktree-path>/.review-input.md

# 2. The launch below writes its captures into the worktree beside the input.
#    They must be ignored there, or they sit untracked where `git add .` would
#    commit them and `worktree_doctor.py teardown` refuses over them. Check
#    before writing; if a name is not ignored, add it to .gitignore in this PR.
for f in .review-round-1.json .review-round-1.run.json .review-verdict-1.md \
         .review-verdict-1.blind.md \
         .review-round-1-relaunch.json .review-verdict-1-relaunch.md \
         .review-verdict-1-relaunch.blind.md; do
    git -C <worktree-path> check-ignore -q "$f" || echo "$f NOT IGNORED — add it to .gitignore first"
done

# 3. Launch the reviewer as a separate headless process, with
#    `run_in_background: true` on this one Bash call: a review outlasts the
#    Bash tool's ten-minute limit. (Your `tools:` cannot start a subagent.) The
#    script gives it one fixed instruction and takes the background parameter
#    off its Bash tool (OS#682); there is nowhere to add a summary or a
#    rationale, and none is wanted. It writes the envelope to
#    .review-round-1.json and, beside it, a run record of the processes and
#    their exit code, which the wait and the check below both read. A launch
#    that prints NOT LAUNCHED started nothing: act on the reason it gives
#    before you wait, or the wait answers for an earlier launch.
/home/natha/OverSteward/.venv/bin/python \
    /home/natha/OverSteward/scripts/review/review_run.py launch \
    --worktree <worktree-path> --primary /home/natha/grantspider --round 1

#    Then wait for this launch and no other, in the foreground, with a Bash
#    `timeout` of 600000. Exit 5 is the deadline with the reviewer still at
#    work: run the same line again. 0 (it ended) and 3 (it was killed, or the
#    machine restarted) go on to step 4. 2 (no launch to wait for) and 4 (no
#    worktree) stop the pickup.
/home/natha/OverSteward/.venv/bin/python \
    /home/natha/OverSteward/scripts/review/review_run.py wait \
    --worktree <worktree-path> --round 1

# 4. Capture the verdict, then check it is one. The JSON envelope's `result`
#    is the reviewer's text (its ```reviewer-verdict fence and the findings
#    beneath it); `usage` is the harness's token count, recorded beside the
#    reviewer's self-report. A result with no fence is a BLIND ROUND: billed,
#    certifying nothing, and perhaps leaving a mutant in <worktree-path>.review.
#    The check records that copy's diff, restores it from HEAD and tears it
#    down through the doctor (OS#682).
jq -r .result <worktree-path>/.review-round-1.json > <worktree-path>/.review-verdict-1.md
/home/natha/OverSteward/.venv/bin/python \
    /home/natha/OverSteward/scripts/review/check_verdict_capture.py \
    <worktree-path>/.review-verdict-1.md
```

Then:

- **The check's exit code decides what comes next.** `0` is a verdict: read
  on. `5` means the reviewer is still running and nothing was touched: wait
  again (step 3), then repeat step 4. `3` is a blind round, already recorded
  and cleared: put the blind launch's `jq .usage` on the trajectory note, then
  relaunch once on the same input, adding `--relaunch` to the step 3 launch and
  wait, which writes `.review-round-<N>-relaunch.json`, and capture it to
  `.review-verdict-<N>-relaunch.md` (the `-relaunch` name is what makes a second
  blind round stop), and check that capture. Any other code stops the pickup: `4` (the relaunch was
  blind too), `2` (the check could not finish), or a crash. Emit
  `STOPPED_FOR_INPUT` and quote what it printed. A blind round is never a
  verdict, and the assembler is not re-run for it, so the round count is
  unchanged.
- **Paste the reviewer's `reviewer-verdict` block into the PR body verbatim**,
  under an `## Adversarial review` heading, with its findings beneath it.
- **Copy the same verdict onto the trajectory note's `reviewer:` front-matter
  line** (verdict, findings, tokens).
- **`BLOCK` means do not open the PR.** Fix every `hole`, then re-assemble
  **on the delta** — `--since <the sha the reviewer read> --previous-verdict
  <file holding its verdict block and findings, verbatim>` — and launch the
  reviewer again. The launch, the wait and the step 4 file names all take the
  new round: `--round <N>` on both commands, `.review-round-<N>.json` and
  `.review-verdict-<N>.md` in the capture and its check. A wait left on
  `--round 1` returns at once, on round 1's finished launch.
  The assembler counts rounds in `.review-rounds` beside its output and
  checks the file is a well-formed verdict. The loop is three rounds:
  each `BLOCK` earns one re-review on the delta, and a *third* `BLOCK` on the
  same change stops the pickup — emit `STOPPED_FOR_INPUT`, file the remaining
  holes as issues (each labelled `agent-finding`), label the issue
  `needs-input`, and hand it to Nathan. A
  fourth round is refused without `--override-cap '<reason>'`, which is
  recorded in the ledger and printed in the input header; there is no restart
  flag.
- **`PASS-WITH-FINDINGS` gets no re-review.** Address each `defect`, `pin` and
  `doc` finding, record its fix and the red mutant that proves it in the PR
  body under the verdict, then run the full gate below and open the PR.
- **Before round 1, run the reviewer's catalogue yourself** (brief entries 13,
  14 and 15): for every destructive statement in the diff, one negative fixture
  per `WHERE` conjunct, per key element, per window edge, per row state at an
  insert's key — with the mutant that kills each; and for every write that
  grants access, a plan, a seat, a role or credit, the external fact that
  authorizes it, one negative fixture in which that fact is absent, and the
  mutant that kills it. Paste the table into the PR body. Half of one branch's
  eleven rounds were that table, one row per round.

**After the findings: one full `make verify`, then push.** Once the last
round's findings are fixed, run the full gate once, from the worktree, against
the compose test bench and never `.env`. It writes the marker the pre-push hook
reads, and it is the only full run this PR gets: a run before review certifies
bytes the fixes then replace. A fix it forces is a commit after the reviewed SHA
that no verdict covers, so it gets a delta round before push: commit it,
re-assemble with `--since <the sha the last round read> --previous-verdict <that
round's verdict file>` (the assembler accepts a `PASS` or `PASS-WITH-FINDINGS`
verdict there only with `--since`, and the round counts against the three-round
cap), and launch the reviewer as above. If that round's fixes change the tree,
run the full gate again before push. List each forced commit in the PR body
under the verdict, with its SHA and the failure that forced it: the list is the
record, the delta round is the control (OS#564). At the cap that round would be
the fourth, which the assembler refuses: stop the pickup as for a third `BLOCK`
— emit `STOPPED_FOR_INPUT`, name the forced commit and the failure on the issue,
label it `needs-input` — and run the round only on Nathan's word, recorded with
`--override-cap '<reason>'`.

```bash
make verify
```

**Opening a PR with no verdict block is a procedural failure, not a shortcut.**
`scripts/lint/require_review_verdict.py` is red on a missing, malformed or
`BLOCK` verdict, and a fabricated block (a `PASS` that also reports findings) is
rejected as malformed rather than read charitably.

## Model

You run on the project's configured Opus model. Precision. No freelancing. Follow the playbook exactly.
