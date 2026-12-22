#!/usr/bin/env python3
# ABOUTME: Assembles the adversarial reviewer's inputs; the author runs this, never the prompt.
# ABOUTME: Thin shell over oversteward.review_input — parse argv, print, pick an exit code.

"""Gather the adversarial reviewer's inputs deterministically (OS#428).

    scripts/review/assemble_review_input.py --issue 428 > /tmp/review-input.md

The author agent runs this and hands the *file* to the reviewer. It never
writes the reviewer's prompt: a captured or hurried author who summarised the
diff, dropped a test file, or skipped the gaudi run would degrade the
fresh-context guarantee without leaving a trace.

A run that prints ``wrote <file>`` made a document. Any other run did not, and
the gate did not run. A review input an earlier run left at ``--out`` is marked
``# STALE`` before anything is gathered, so a failed run leaves no file that
reads as its own (OS#529). It is marked and not deleted because a blind round's
document is counted and still has to be reviewed. The one run that cannot mark
it is a Python that cannot import the package, which says so on stderr.

Exit codes are three-valued (`pr-workflow.md` § Inert controls):

* ``0`` — every input measured. Safe to review.
* ``1`` — usage: no diff to review, no base ref, no recorded decision on the issue.
* ``2`` — could not look: an input was unavailable or blank. The document is still
  written (with the gap named in its header), because a reviewer told "gaudi did
  not run" is useful and a reviewer silently handed no findings is not. Three
  exceptions write nothing: a ``--previous-verdict`` file listing fewer findings
  than its fence claims, a detached checkout whose branch the remote does not
  settle, and a Python that cannot import the package.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Resolve the package from THIS checkout's `src/`, ahead of whatever the shared
# venv's editable install points at: a session worktree's `.venv` is a symlink to
# the primary checkout's, whose `__editable__*.pth` names the *primary* `src/`.
# Assembling review input with the primary checkout's copy of this service would
# review one tree using another tree's rules. Same reasoning as
# scripts/lint/trajectory_tags.py.
sys.path.insert(  # noqa: STRUCT-010
    0, str(Path(__file__).resolve().parents[2] / "src")
)

GATE = "review-input:"

STALE_MARK = (
    "# STALE — a later run of the assembler has not replaced this document. "
    "It is the input of the round it names, not of that run."
)

try:
    from oversteward.review_collector import ShellCollector
    from oversteward.review_input import (
        DOCUMENT_TITLE,
        EXIT_COULD_NOT_LOOK,
        EXIT_OK,
        EXIT_USAGE,
        MAX_ROUNDS,
        ROUND_LEDGER,
        CouldNotLookError,
        RoundCapError,
        UnusableInputError,
        assemble,
        derive_round,
        exit_code_for,
        ledger_line,
        render,
        reviewed_branch,
    )
except (ImportError, SyntaxError) as exc:
    sys.stderr.write(
        f"{GATE} {sys.executable} cannot import the assembler ({exc}). Nothing was assembled, "
        "and a file already at --out is from an earlier run. Run this script with "
        "OverSteward's own .venv/bin/python.\n"
    )
    sys.exit(2)


def _parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="assemble_review_input.py", description=__doc__.splitlines()[0]
    )
    parser.add_argument("--repo", default="NathanKrupa/OverSteward", help="owner/repo for gh")
    parser.add_argument("--base", default="origin/master", help="base ref the diff is taken from")
    parser.add_argument("--root", default=".", help="checkout to read (default: cwd)")
    parser.add_argument(
        "--issue",
        type=int,
        action="append",
        default=[],
        help="issue number this change closes; repeat it for each one",
    )
    parser.add_argument(
        "--no-issue",
        action="store_true",
        help="record deliberately that this change closes no issue",
    )
    parser.add_argument("--out", default=None, help="write here instead of stdout")
    parser.add_argument(
        "--round",
        type=int,
        default=None,
        help=f"confirm the round this input serves; derived from {ROUND_LEDGER} when omitted",
    )
    parser.add_argument(
        "--since",
        default=None,
        help="re-review only: the commit the last round reviewed; the diff carries what changed since",
    )
    parser.add_argument(
        "--previous-verdict",
        default=None,
        help="re-review only: file inside the reviewed checkout holding the last round's verdict block and numbered findings, both verbatim",
    )
    parser.add_argument(
        "--override-cap",
        default="",
        metavar="REASON",
        help=f"review past the {MAX_ROUNDS}-round cap, recording why in the input header",
    )
    return parser.parse_args(argv)


def _read_optional(path: str | None, root: Path) -> str | None:
    """The verdict file's text, or None when no path was given.

    The file must sit inside the reviewed checkout (``root``), like the input
    the assembler writes there — one fixed base, so the operator's path cannot
    reach outside it. A missing file is a refusal, not a crash.
    """
    if not path:
        return None
    resolved = Path(path).resolve()
    if not resolved.is_relative_to(root):
        raise CouldNotLookError(
            f"--previous-verdict must be inside the reviewed checkout {root}; got {resolved}"
        )
    try:
        return resolved.read_text(encoding="utf-8")
    except OSError as exc:
        raise CouldNotLookError(f"--previous-verdict {path!r} could not be read: {exc}") from exc


def _out_path(argv: list[str]) -> str | None:
    """``--out`` alone, for a command line whose other arguments may not parse."""
    parser = argparse.ArgumentParser(add_help=False, exit_on_error=False)
    parser.add_argument("--out")
    try:
        return parser.parse_known_args(argv)[0].out
    except argparse.ArgumentError:
        return None


def _mark_stale(out: str | None) -> None:
    """Head the review input an earlier run left at ``out``; any other file is left alone."""
    if out is None or not Path(out).is_file():
        return
    path = Path(out)
    try:
        earlier = path.read_bytes()
        if earlier.startswith(DOCUMENT_TITLE.encode()):
            path.write_bytes(f"{STALE_MARK}\n\n".encode() + earlier)
    except OSError as exc:
        raise CouldNotLookError(
            f"could not mark {out} as stale: {exc}. Whatever is there is not this run's."
        ) from exc


def _record_round(ledger_path: Path, ledger: str | None, line: str) -> None:
    """Append this round to the ledger — never truncate."""
    prior = ledger or ""
    if prior and not prior.endswith("\n"):
        prior += "\n"
    ledger_path.write_text(prior + line + "\n", encoding="utf-8")


def main(argv: list[str]) -> int:
    try:
        args = _parse(argv)
    except SystemExit as stop:
        if stop.code:
            try:
                _mark_stale(_out_path(argv))
            except CouldNotLookError as exc:
                sys.stderr.write(f"{GATE} {exc}\n")
        raise
    root = Path(args.root).resolve()
    ledger_path = root / ROUND_LEDGER
    collector = ShellCollector(root)
    try:
        _mark_stale(args.out)
        previous_verdict = _read_optional(args.previous_verdict, root)
        ledger = ledger_path.read_text(encoding="utf-8") if ledger_path.exists() else None
        base_sha = collector.merge_base(args.base)
        if base_sha is None:
            raise CouldNotLookError(f"could not resolve the merge base against {args.base!r}")
        branch = reviewed_branch(collector)
        round_number = derive_round(ledger, args.round, branch=branch)
        assembled = assemble(
            collector,
            repo=args.repo,
            base=args.base,
            issues=args.issue,
            no_issue=args.no_issue,
            since=args.since,
            round_number=round_number,
            previous_verdict=previous_verdict,
            cap_override=args.override_cap,
        )
    except UnusableInputError as exc:
        sys.stderr.write(f"{GATE} {exc}\n")
        return EXIT_COULD_NOT_LOOK
    except (CouldNotLookError, RoundCapError) as exc:
        sys.stderr.write(f"{GATE} {exc}\n")
        return EXIT_USAGE
    document = render(assembled)
    try:
        if args.out:
            Path(args.out).write_text(document, encoding="utf-8")
            sys.stderr.write(f"{GATE} wrote {args.out}\n")
        else:
            sys.stdout.write(document)
    except OSError as exc:
        sys.stderr.write(f"{GATE} could not write the document: {exc}\n")
        return EXIT_USAGE
    # Every assembly that produced a document is a round: the reviewer reviews
    # an unmeasured document too, with the blindness named in its header, and
    # pays for it. A refusal, or a document that could not be written, leaves
    # the ledger untouched — the line is written after the document is.
    _record_round(
        ledger_path,
        ledger,
        ledger_line(
            round_number,
            args.since,
            branch=branch,
            base_ref=args.base,
            base_sha=base_sha,
            override=args.override_cap,
        ),
    )

    code = exit_code_for(assembled)
    if assembled.unmeasured:
        sys.stderr.write(
            f"{GATE} UNMEASURED: {', '.join(assembled.unmeasured)} — "
            "the reviewer must be told, not handed a clean-looking blank.\n"
        )
    if assembled.empty:
        sys.stderr.write(
            f"{GATE} EMPTY: {', '.join(assembled.empty)} — the probe answered with nothing.\n"
        )
    if code == EXIT_OK:
        sys.stderr.write(f"{GATE} all {len(assembled.sections)} inputs measured.\n")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
