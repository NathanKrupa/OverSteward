---
date: 2026-12-22
repo: oversteward
branch: fix/issue-934-sentry-refusing
issues:
  - oversteward#934
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=3 tokens=unknown (harness: 111238 cache-write, 622890 cache-read, 10962 output)
---

# Trajectory — The Sentry sweep says when Sentry is refusing events

## Context

While the organization's error quota is spent, Sentry stores nothing new, so the
sweep's queue drains and the sweep reported "nothing to triage" and exited 0
(OS#934). The sweep also read only the first page of each project's issues, an
open thread of the OS#933 note.

## Trajectory

**Shapes first.** A read-only probe settled what the issue left open. One request
grouped by category, outcome and reason returns everything. The SDKs' own
`ratelimit_backoff` discards were by far the larger number, so a count of
`rate_limited` alone would have understated the loss badly. Check-ins showed a
second refusal the issue did not name: `invalid_monitor`, where Sentry takes no
check-in from that job at all.

**The rule.** Three states, by UTC day: refusing, partly refused, over. The partial
case looks at two days and not one, because a sweep run minutes after midnight UTC,
which is evening in Nathan's zone, would otherwise read a new empty day as recovery.
Partly refused exits 1, since the sweep is run daily and part of that day is missing.
A refusal over for a full day exits 0 and is still said, but only once something
has been accepted on a later day.

**Unreadable counts** do not throw the queue away: it was read, so it is printed
and can be recorded, under a first line that says "could not look", with exit 1.

**Paging** takes the cursor from the Link header and never its URL, so the token
goes only to the configured host.

**The scheduled unit** is weekly, not nightly, and runs `claude -p`, so systemd never
sees the sweep's exit code. Its README said a failed unit is the signal; it now says
the opposite is the case.

**Review.** One round. It found that a quota spent partway through a day, followed
by quiet days, read as "accepting again" and clean: my rule treated accepted and
refused on one day as recovery, against the module's own sentence that quiet days
prove nothing. Three constants or sort keys had no test. All fixed.

## What worked

- [functional] Probing the live API for shapes and reason names before writing a rule — it turned up the back-off discards and the refused monitors, neither of which the issue had measured
- [process] Writing the new tests against the wire and the CLI rather than the new module — all but two ran on the unfixed code and failed on their own assertion, and none on an import

## What didn't  (cost: trivial)

- [process][trivial] Three mutants survived the first pass, each because the fixture gave the same answer both ways: no refusal before the last accepted day, reasons already in order, and an empty-days body refused earlier by another check → remedy: none
- [functional][trivial] I wrote the fixture for a quiet spell after a refusal on a later day than the last accepted one, and never the same-day tie, which daily counts cannot order → remedy: for any rule that compares two dates, write the fixture where they are equal

## What was learned

- [functional] A sweep that reads a vendor's store must also ask what the vendor turned away, because an empty store and a closed door look the same from inside → promote: doctrine

## Tools

- none beyond the usual gates

## Open threads

- `sentry-triage.service` still says "no recorded verdict" in its `Description=`; systemd files were out of scope here.
