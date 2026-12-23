---
date: 2026-12-22
repo: oversteward
branch: fix/issue-516-shelve-children
issues:
  - oversteward#516
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=4 tokens=unknown
duration: "35min"
---

# Trajectory — shelving an epic on the Estate Board closes its open children first

## Context

Shelving a stalled epic closed the epic and left its children open. The next
rebuild read that as "epic closed with children open" and asked again (OS#516).

## Trajectory

A ruling now runs over a list of issues: each open child, then the epic. Every one
gets the same comment under one marker, and each is read back before the next is
written, so a ruling that stops leaves an open epic with fewer children.

A second tap has to continue the first ruling, not start another. The error that
stops a ruling carries its key, the card keeps it, and the next tap sends it back;
under a known key every issue is searched for the marker before it is commented on.

The "close them" half of "epic closed with children open" uses the same path and
never writes to the epic.

## What worked

- [design] Confirming each child before moving on — the epic can never be closed over a child GitHub does not yet show closed.
- [tooling] Naming the node test behind each kill; pytest reports the whole node suite as one test, so its kill list says nothing about which guard was hit.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [functional][trivial] The mutant that drops `childrenOnly` survived: a closed epic is skipped anyway → remedy: two cases differ, a ruling with no child named and an epic reopened while the ruling runs. The first got its test; the review found the second still unmeasured, and it has one now.
- [design][minutes] The card gave the number of children it would close, not which. A child is any issue the epic's body mentions, so a count hid unrelated ones → remedy: the card names each issue.

## What was learned

- [functional] "Resume" needs the first attempt's identity kept somewhere the second attempt can read; a fresh id per tap would have commented twice → promote: none

## Tools

- node --test [used] — the page script's own suite

## Open threads

- The published board page carries the old script until a session rebuilds and publishes it.
