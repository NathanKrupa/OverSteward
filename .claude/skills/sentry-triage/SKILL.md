---
name: sentry-triage
description: "Drain the Sentry queue to inbox zero on *issues* — sweep every unresolved Sentry issue with no recorded verdict, or whose verdict has lapsed, then fix it, file it, or resolve it with a reason. Deterministic and zero-LLM. Invoke at the START of a session, when Nathan says \"sentry\" / \"/sentry-triage\", or when asked what production errors are outstanding."
---

# /sentry-triage — every Sentry issue read, none left unread

Steady state, agreed with Nathan 2026-08-10: **inbox zero on Sentry *issues*,
not zero events.** Every Sentry issue is fixed, filed as a repo issue, or
resolved-with-reason — never left sitting unread. Sentry's own email alerts are
Layer 0; they tell you something happened. This is the pull side, and it is what
makes "nothing new" a fact rather than an assumption.

Run from the **OverSteward** working tree:

```bash
export PYTHONPATH="$PWD/src"
TRIAGE=".venv/bin/python scripts/sentry_triage.py"
```

The token comes from `SENTRY_API_TOKEN`, read in-process from the repo-root
`.env` by the tool's own factory. **Never `source .env`, never put the token on a
command line** (credential-hygiene.md).

## Step 1 — sweep

```bash
$TRIAGE sweep
```

It enumerates the org's projects at runtime (no hardcoded slugs — GS#2187
renames `python` to `grantspider`), lists every unresolved issue, and subtracts
everything already ruled on. A `filed` verdict counts only while its repo issue is
open (OS#856). A `fixed` or `noise-resolved` verdict counts only while the error
has not been seen since: an event at or after the time the verdict was recorded
ends it, and so does a time that cannot be read (OS#933). An issue whose verdict
ended is listed again, with `back in the queue: …` under it saying why. Every
entry prints its last-seen time, which tells a dead error from a live one.

The first lines say whether Sentry is **taking events in**, one line for errors
and one for cron check-ins, from its own counts for the last 30 days (OS#934). An
error it refused was never stored, so it is in no queue:

| first line | meaning | exit |
|---|---|---|
| `Sentry is REFUSING …` | refused, and nothing accepted since; names the last day one was accepted and the number refused from that day on | 1 |
| `Sentry REFUSED some …` | accepted too, but refused today or yesterday (UTC), or on the last day one was accepted | 1 |
| `…, and accepting again` | refused earlier, then a full day without it, and accepted on a later day | 0 |
| `… none refused since …` | nothing was refused; a quiet period, with nothing accepted either, is no alarm | 0 |
| `UNWATCHED: …` | the cron monitors Sentry has disabled, printed on every run while there are any; Sentry takes no check-in for those jobs, so it will not say when one stops | 0 |
| `COULD NOT LOOK …` | the counts, or the list of monitors, could not be read | 1 |

Refused means turned away at a limit (`rate_limited`, `abuse`), dropped unsent by
an SDK that Sentry told to back off (`ratelimit_backoff`), or, for a check-in, sent
for a monitor Sentry will not take (`invalid`): a refused check-in hides a missed
job. Sampling, filters and network errors are not refusals.

A plan with fewer monitor seats than jobs keeps some monitors disabled for good, and
Sentry refuses check-ins sent to one as `invalid_monitor` (OS#941). In a project
with a disabled monitor those refusals do not turn the sweep red: the check-in line
ends `Not counted: N refused in a project with a disabled monitor`, and the
`UNWATCHED` line names the jobs. In a project with none disabled they still exit 1,
and so does a quota refusal anywhere, including one of a disabled monitor's own
check-ins, which Sentry has also been seen refusing as `over_quota`. Sentry's counts do not name the monitor, so a
second monitor failing as `invalid_monitor` in a project that also has a disabled one
is not told apart.

**Exit codes carry meaning — do not collapse them.**

- **0** — a measured answer. Either a queue, or `Sentry ledger current — nothing to triage.`
- **1** — **not** a clean sweep. Either Sentry (auth, network, a 5xx, a full page that does not say whether more follow) or the state of an issue a `filed` verdict names could not be read, and no queue is printed; or Sentry is refusing events that no disabled monitor explains, or its counts or monitors could not be read, and the queue it did store is printed. Rule on that queue as usual, and report the refusal: it is a finding, and an empty queue under it is not "nothing to triage".
- **2** — not configured to look (`SENTRY_API_TOKEN` missing), or an impossible request.

"I found nothing" and "I could not look" print differently on purpose. A red
exit here is a finding to report, never a quiet morning.

## Step 2 — give every swept issue a verdict

One of three. There is no "later" — "later" is how an inbox stops being zero.
`fixed` and `noise-resolved` last until the error happens again; `filed` lasts as
long as its issue is open.

| verdict | when | what else to do |
|---|---|---|
| `fixed` | small enough to fix in-session | ship the fix, then `--resolve` |
| `filed` | real, but bigger than this session | open a repo issue in the **owning** repo with `gh`, labelled `agent-finding` — that is the real tracker |
| `noise-resolved` | not a defect (retired cron, expected 404, third-party bot) | `--resolve` with the reason as the ref |

```bash
# filed — the repo issue is the durable record; the ledger just remembers the ruling
gh issue create --repo NathanKrupa/grantspider --label agent-finding --title "..." --body "..."
# start --ref with the issue itself (GS#, AG#, OS# or owner/name#): the sweep reads its state
$TRIAGE record PYTHON-9 filed --ref "GS#2166"

# fixed or noise — resolve in Sentry too
$TRIAGE record AIGRANTHELPER-2A fixed --ref "AG#1527" --resolve
$TRIAGE record AIGRANTHELPER-1W noise-resolved --ref "retired B2 cron, endpoint gone" --resolve
```

**When a filed issue comes back**, its repo issue has closed. If the fix shipped,
record `fixed` with `--resolve`; if the error still happens, file it again.

**When a `fixed` or `noise-resolved` issue comes back**, the error happened after
that verdict. Compare its last-seen time with the deploy that carried the fix: an
event from before the deploy takes `fixed` again, and one from after it means the
fix did not hold.

**Resolved, never ignored.** Ignoring silences a regression; resolving means the
issue reopens in Sentry if it happens again, and the sweep lists it. `--resolve` posts the `--ref` text as a
Sentry comment first, then sets the status — so a Sentry failure can never leave
a ledger claiming a resolution that never happened.

`--resolve` is deliberately not automatic: a `filed` issue is still broken and
must stay unresolved in Sentry.

## Step 3 — record the verdict, or the queue never drains

Recording is the whole mechanism. An unrecorded issue is simply at the head of
the list again next sweep, and the queue never reaches zero — the same defect
the kaizen ledger exists to correct. `record` reads the last sweep's snapshot,
so it needs no network and works after the issue was resolved in Sentry.

Verify before moving on:

```bash
$TRIAGE sweep    # the ones you ruled on should be gone
```

## Scope rules

- **Nathan's assigned work always goes first.** Surface the queue, do his work,
  then drain. An urgent production fix must never wait behind a triage pass.
- **It is a pass, not a gate.** A partial drain recorded honestly beats a full
  drain that blocks the day.
- **Fixes flow through a worktree PR** like everything else (OS#90 — never commit
  to the primary checkout's `master`).
- **Zero LLM calls in the tool.** It decides what is *unread*; you decide what to
  do about it.

## Reporting

Two or three lines: how many were swept, how many were ruled on and how, and how
many remain. When events are being refused, say that first, with the date and the
number. On exit 1 or 2, report the breakage loudly instead — an unreadable
Sentry reported as a clean queue is the exact failure this pass exists to
prevent.
