#!/usr/bin/env python3
# ABOUTME: OUTER entrypoint for the weekly north-star review — the tenth session-start sweep (OS#891).
# ABOUTME: Thin: parse args, call the north-star review service, print; exit 0 measured, 1 unreadable, 2 none.

"""Is each repo's north star still being re-read against what merged?

* **0** — measured: every declared repo is either not due or was measured
  (its scorecard and its merged PRs both read). ``record`` wrote its verdict.
* **1** — could not read: a due repo's scorecard command failed or printed
  something that is not a scorecard (an unknown ``schema`` included), GitHub
  could not be read, or the registry or the ledger could not be read.
* **2** — nothing configured: no context declares a north star, or a due repo
  declares no scorecard command. ``record`` also exits 2 on a verdict it
  refuses, having written nothing.

Every sweep that could read the registry and the ledger appends its closing row,
zero included; one that could not leaves none, and so reads as a run that never happened.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import yaml

from oversteward.north_star import NorthStarDeclarationError
from oversteward.north_star.render import render_record, render_sweep
from oversteward.north_star.review import (
    EXIT_NOT_CONFIGURED,
    EXIT_UNREADABLE,
    VERDICTS,
    LedgerUnreadable,
    MergedPulls,
    NorthStarLedger,
    RecordError,
    ScorecardRunner,
    record,
    sweep,
    targets,
)
from oversteward.north_star.sources import GithubMergedPulls, ScorecardCli

REPO_ROOT = Path(__file__).resolve().parent.parent
REGISTRY_PATH = REPO_ROOT / "registry.yaml"
LEDGER_PATH = Path.home() / ".local" / "state" / "oversteward" / "north-star-review.jsonl"


def _fail(message: str, code: int) -> int:
    print(f"ERROR: {message}", file=sys.stderr)
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="north_star_review.py",
        description="Weekly review of each declared north star against what merged.",
    )
    sub = parser.add_subparsers(dest="command")
    rec = sub.add_parser("record", help="Record a repo's weekly review as done.")
    rec.add_argument("repo", help="The registry id the sweep printed, e.g. grantspider")
    rec.add_argument("verdict", choices=VERDICTS)
    rec.add_argument("--note", required=True, help="One line: what the review concluded.")
    return parser


def main(
    argv: list[str],
    *,
    registry_path: Path = REGISTRY_PATH,
    ledger: NorthStarLedger | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    run_scorecard: ScorecardRunner | None = None,
    merged_pulls: MergedPulls | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    store = ledger if ledger is not None else NorthStarLedger(LEDGER_PATH)
    try:
        registry = yaml.safe_load(registry_path.read_text(encoding="utf-8")) or {}
        declared = targets(registry)
    except (OSError, yaml.YAMLError, NorthStarDeclarationError) as exc:
        return _fail(f"could not read the registry's north stars — {exc}", EXIT_UNREADABLE)
    try:
        if args.command == "record":
            ids = [target.star.repo for target in declared]
            row = record(store, ids, args.repo, args.note, now())
            print(render_record(row))
            return 0
        result = sweep(
            declared,
            ledger=store,
            now=now(),
            run_scorecard=run_scorecard or ScorecardCli(),
            merged_pulls=merged_pulls or GithubMergedPulls(),
        )
    except (LedgerUnreadable, OSError) as exc:
        return _fail(f"could not read or write the ledger — {exc}", EXIT_UNREADABLE)
    except RecordError as exc:
        return _fail(str(exc), EXIT_NOT_CONFIGURED)
    print(render_sweep(result), end="")
    return result.exit_code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
