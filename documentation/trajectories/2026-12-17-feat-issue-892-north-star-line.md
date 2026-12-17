---
date: 2026-12-17
repo: oversteward
branch: feat/issue-892-north-star-line
issues:
  - oversteward#892
session_kind: in-session-pickup
duration: 75min
reviewer: PASS-WITH-FINDINGS findings=2 tokens=unknown (harness usage 1077341)
---

# Trajectory — issues name the north-star row they move, with a dispatch preflight notice

## Context

OS#892: issues named their capability (`Capability:`, OS#640) but not which
success-scorecard row they move, so off-mission work was invisible until after
it merged, and the weekly north-star review (OS#891) had nothing to attribute
merged PRs by. OS#893 (merged earlier today) put the `north_star:` declaration
in `registry.yaml` and its reader in `src/oversteward/north_star/`; this PR
builds the line, its one matcher, and the notice on top of that reader.

## Trajectory

- Found the Capability notice is an inline `grep -E` in dispatch `SKILL.md` §2,
  while the tribe-displacement notice is a verb, `scripts/intake.py displaced`.
  The issue asks for one matcher function the skill calls, so the north-star
  notice copies the `displaced` shape (verb, exit 0 either way, 1 on a failed
  read or a closed issue, 2 on an unknown repo) and leaves the Capability grep
  as it is.
- The matcher, `north_star_line(body) -> str | None` in
  `src/oversteward/intake/north_star.py`, returns the named row rather than a
  bool, because OS#891's sweep lists each merged PR's row. It takes the
  Capability grep's prefix rule (whitespace, `>`, `*`, `-`, bold) and adds what
  the grep cannot do: skipping fenced code blocks, with a closing fence that
  must repeat the opening's character, be at least as long, and carry nothing
  else.
- A repo with no declaration gets no notice and no GitHub read: the verb checks
  the registry before listing issues, so an undeclared repo can never print
  "could not read" for a line it never asks for. A malformed declaration exits
  2 with a message, never a traceback.
- `Deps` gained a required `north_star` lookup instead of a defaulted one: a
  default of "declares none" would have been the silent form of forgetting to
  wire it, and a test reads the live registry through `_live_deps()` to pin
  the wiring.
- The cross-repo filer is stdlib-only and byte-copied into both Claude homes,
  so it cannot read `registry.yaml`, and the row is the filer's judgement in
  any case. It takes `--north-star <row>` and puts the line after a leading
  `Capability:` line (else first); a blank or multi-line row exits 2 before
  `gh` runs. A test feeds its output to the intake matcher, so the two cannot
  drift apart.
- Mutation pass by file, 30 mutants, all killed by a named test. The first run
  reported three CLI mutants as INVALID: the classifier counted lines starting
  `ERROR`, and the CLI's own `ERROR:` stderr, echoed in pytest's captured
  output, matched. Matching `ERROR ` (pytest's own error prefix) and printing
  each run's summary line showed three ordinary kills.
- Round 1 (PASS-WITH-FINDINGS, two defects). A fence opened after a
  blockquote `>` or a list indent did not hide the line inside it, though the
  docstring, the SKILL notice and the acceptance all say a fenced line does
  not count; and a row in backticks came back with a trailing backtick, which
  OS#891 would count as a different row. The fence pattern now allows any
  blockquote, indent or list-marker prefix, and the row loses trailing
  emphasis and code-span markup. Each fix landed with a test seen red first,
  and the re-run mutation pass (33 mutants) adds four that each kill.

## What worked

- [design] Mirrored the `displaced` verb rather than the Capability grep — the issue's "one function the skill calls" ruled out a second inline regex, and the verb's exit-code contract was already documented in §2.
- [functional] Checking the declaration before reading GitHub — an undeclared repo's answer depends on nothing remote, and a broken-GitHub fixture proves the read never happens.
- [tooling] A cross-test between the stdlib filer and the intake matcher — the filer cannot import the matcher, so the test is the only thing that keeps the line it writes readable by the line's one reader.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [functional][minutes] The fence rule copied CommonMark's top-level form (`^ {0,3}`) while the line rule accepted any `>` or list prefix, so a fenced example inside a list item still counted as a declaration — two rules reading one body disagreed on what a line's prefix may be → remedy: give the fence and the line the same prefix vocabulary, and fixture each container (list, blockquote, numbered).

- [tooling][minutes] The mutation classifier read the CLI's `ERROR:` stderr lines, echoed in pytest's captured output, as pytest collection errors and called three real kills INVALID — a prefix match on `ERROR` cannot tell the two apart → remedy: match `ERROR ` with the space, and print pytest's summary line beside every verdict.

## What was learned

- [process] A mutation classifier keyed on a line prefix must be checked against a CLI that prints the same prefix — a tool under test that writes `ERROR:` makes a naive `startswith("ERROR")` read every kill as an invalid mutant → promote: lessons.jsonl.
- [design] A dependency that decides whether a check applies at all should be a required seam, not a defaulted one — a default of "does not apply" is indistinguishable from forgetting to wire it → promote: none.

## Tools

- `scripts/intake.py north-star <repo> <n>` NEW — the dispatch preflight notice for a missing `North star:` line.
- `shared/scripts/telegraph/file_cross_repo_issue.py --north-star <row>` NEW — files the line into a cross-repo issue.
- `scripts/estate_map.py render --write` / `check` used — the os.dispatch row's module count; 13 findings, all AG/GS, unchanged.

## Open threads

- OS#891's sweep consumes `oversteward.intake.north_star.north_star_line`.
- The Capability notice stays an inline grep in `SKILL.md` §2; moving it behind the same verb shape is not in this issue's scope.
