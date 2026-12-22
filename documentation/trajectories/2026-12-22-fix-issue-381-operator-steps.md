---
date: 2026-12-22
repo: oversteward
branch: fix/issue-381-operator-steps
issues:
  - oversteward#381
  - oversteward#561
  - oversteward#631
session_kind: in-session-pickup
reviewer: PASS-WITH-FINDINGS findings=3 tokens=unknown (harness: 117782 cache-write, 630544 cache-read, 11870 output)
---

# Trajectory — Operator steps can be cancelled and edited, keep their text, and never share a number

## Context

The operator-steps CLI had no honest way to retire a step that was no longer
needed (OS#381), let Todoist's Markdown eat the wildcards in a permission rule
(OS#561), and once gave out a number it had closed seconds before (OS#631).

## Trajectory

**Numbers.** Todoist's completed listing lags a close, so no reading of Todoist
alone can be trusted at that moment. Each number is now also written to one file in
the state directory, under a lock and before its step is created. That covers two
sessions adding at once on this machine, from any checkout. It does not cover a
second machine. A create that fails leaves a gap in the numbers, which is harmless;
a number given twice is not.

**Literal text.** The issue offered fencing each line that holds a mark. Counting
the marks in the existing steps, without reading their text out, ruled that out:
207 of 322 descriptions hold an underscore inside a word and 111 hold a URL, so
two steps in three would have become code blocks with dead links. Each word that
needs it goes in a code span instead. Todoist documents code formatting as the way
to stop its editor reformatting text, and its open-source editor library parses
descriptions as CommonMark; a backslash escape is not documented for users at all.
An existing code span, code block, link or plain URL is left alone.

**Cancel and edit.** The reason goes on the step as a comment opening `CANCELLED:`,
written before the close, so a failed comment leaves the step open. A comment
cannot damage the description, which an append could. A repeating step is refused,
because closing one only moves it to its next date. `edit` sends one request with
only the fields it was given, prints the old text first and refuses to blank a
field.

**Review.** One round, three findings, all fixed on this branch. The protection
rewrote code blocks that Markdown already recognises when they sat in a list or a
quote or carried a longer info string, so it now tracks list columns, quotes and
open paragraphs. `edit` accepted a title holding only the step's number. Six guards
had no test; each now has one, and a mutant that reddens it.

Nothing was written to Todoist: only `list` and a read-only count ran live.

## What worked

- [tooling] A random-text check against a real CommonMark parser — it found that ``` followed by prose opens a code block and swallows the line, which none of my examples had
- [functional] Counting mark shapes over the existing steps before choosing the protection — it rejected the issue's own first suggestion in one read

## What didn't  (cost: trivial)

- [process][trivial] A test that ran four claiming processes at once stayed green with the lock deleted, since each finished before the next had started → remedy: hold the lock in the test and assert that the second process waits
- [functional][moderate] The random-text check generated single lines only, so it could not see any fault in lists, quotes or fences, which is where the reviewer found one → remedy: generate multi-line text with block structure when the code under test reads block structure

## What was learned

- [functional] A number allocated from a remote listing needs a local claim, because a listing can lag the write that retired the number → promote: none

## Tools

- `markdown_it` [used] — installed already as a dependency of gaudi's `rich`; the tests render descriptions with it

## Open threads

- A backslash before punctuation is still eaten in a description (`C:\dir\.name`); 20 existing steps hold a backslash.
- A code block left open when its list or quote ends is read as running on, so the text after it can be left unprotected.
- Step titles are not protected, only descriptions.
