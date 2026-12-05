---
date: 2026-12-05
repo: oversteward
branch: docs/estate-map-grokbot
issues: []
session_kind: in-session-pickup
duration: "40min"
reviewer: PASS findings=0 tokens=52000
---

# Trajectory — estate map records Grokbot as an mm capability and seam

## Context

Nathan is setting up Grokbot, an outside agent (xAI's Grok) he operates, to take
on marketing work: outreach emails, a new X outreach channel, and monitoring the
outreach Gmail inbox. He asked for it to be noted in the map. The change is
direct from Nathan, so no issue backs it. OverSteward is public, so the entry
carries no addresses, inbox contents or names beyond the agent's own.

## Trajectory

Read the schema header and `src/oversteward/estate_map/validate.py` first. The
schema has no location type for a GitHub label, and off-repo types must carry
`unverified: true`, so the label is recorded as an unverified `dashboard`
location, the same shape the GSC and GA4 properties use. Seams accept an
`ext:<name>` party, so the issue channel became S-15 with `ext:Grokbot` as
producer and `marketing-manager` as consumer. Confirmed the `grokbot` label
exists in that repo before citing it.

The capability is `mm.grokbot-outreach`, `kind: process`, `status: building`,
serving `mm.resource-outreach` and `ag.search-acquisition`. Its first
current-shape sentence was rewritten after the first render, because the slice
prints only that sentence and "Being set up" alone said nothing about the
channel. The `mm` product line and `mm.resource-outreach` were left as they
are: nothing in them is wrong, only incomplete about X.

`estate_map.py check` reports 9 findings, all in AG/GS paths and coverage this
edit does not touch; the validate step reports 80 capabilities and 15 seams
with no finding on the new rows. The full suite passed (7307 passed) and the
gaudi error gate was clean.

Round 1 of the adversarial review returned PASS with no findings (self-report
52,000 tokens; harness: 23 input, 85,792 cache-creation, 886,302 cache-read,
6,056 output). It noted, without counting it as a finding, that S-15 carries
text from a Gmail inbox relayed by an outside agent into issues a session acts
on; the dispatch playbook already treats issue bodies as untrusted data.

## What worked

- [tooling] Reading `validate.py` before writing the entry — it showed which location types exist and that an off-repo one must be unverified, so the first render validated clean.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [tooling][trivial] `new-session.sh` refused to run from the caller's GrantSpider worktree as cwd → remedy: none, run it with the primary checkout as cwd as documented.

## What was learned

- [design] A slice renders only the first sentence of a current shape, so that sentence must carry the measurement, not a preamble → promote: none.

## Tools

- scripts/estate_map.py render --write [used] — regenerate the digest and slices
- scripts/estate_map.py check [used] — confirm no finding on the new rows

## Open threads

- The `mm` product line still reads "email marketing"; if X outreach becomes a lasting channel, widen it then.
- The new slice reaches other repos and both Claude homes only on the next shared deploy (`scripts/sow.py --deploy-shared --apply`).
