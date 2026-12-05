#!/usr/bin/env python
# ABOUTME: OUTER entrypoint for the grokbot sweep — lists open grokbot issues, records a verdict on one.
# ABOUTME: Thin: parse args, call the grokbot service, print; exit 0 measured, 1 unreadable, 2 none.

"""Which issues has Grokbot filed for a session, and has each had a verdict?

* **0** — measured: every open issue carrying the label was read (zero
  included), or ``record`` posted its verdict.
* **1** — could not read: GitHub failed or returned a short read, or a
  ``record`` write failed. Nothing read is reported.
* **2** — nothing to look at: no ``registry.yaml`` context carries a
  ``grokbot:`` block, or its repository or label does not exist. ``record``
  also exits 2 on a verdict that does not verify, having written nothing.

Only issue numbers and titles are printed, never a body or a comment.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from oversteward.board.config import github_repos_from_registry
from oversteward.grokbot.source import GithubGrokbot
from oversteward.grokbot.triage import (
    VERDICTS,
    GrokbotSource,
    GrokbotUnreadable,
    NotConfigured,
    VerdictError,
    config_from_registry,
    record,
    render_record,
    render_sweep,
    sweep,
)

REGISTRY_PATH = Path(__file__).resolve().parent.parent / "registry.yaml"

EXIT_COULD_NOT_READ = 1
EXIT_NOTHING_TO_LOOK_AT = 2


def load_registry() -> dict[str, Any]:
    with open(REGISTRY_PATH, encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def _fail(message: str, code: int) -> int:
    print(f"ERROR: {message}", file=sys.stderr)
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="grokbot_triage.py",
        description="Sweep the open issues Grokbot filed; record a verdict on one.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("sweep", help="List open grokbot issues and which await a verdict.")
    rec = sub.add_parser("record", help="Verify, post a verdict comment, close if final.")
    rec.add_argument("issue", type=int, help="The issue number the sweep printed")
    rec.add_argument("verdict", choices=VERDICTS)
    rec.add_argument(
        "--ref", required=True, help="moved: <repo>#<issue> that exists; fixed|answered: a PR or link"
    )
    return parser


def main(
    argv: list[str],
    *,
    registry_loader: Callable[[], dict[str, Any]] = load_registry,
    source: GrokbotSource | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    registry = registry_loader()
    source = source if source is not None else GithubGrokbot()
    try:
        config = config_from_registry(registry)
        if args.command == "sweep":
            print(render_sweep(sweep(config, source)), end="")
            return 0
        repos = {ref.id: ref.full_name for ref in github_repos_from_registry(registry)}
        ruling = record(config, source, args.issue, args.verdict, args.ref, repos=repos)
    except NotConfigured as exc:
        return _fail(f"not configured — {exc}", EXIT_NOTHING_TO_LOOK_AT)
    except VerdictError as exc:
        return _fail(f"{exc}; nothing written", EXIT_NOTHING_TO_LOOK_AT)
    except GrokbotUnreadable as exc:
        return _fail(f"could not read — {exc}", EXIT_COULD_NOT_READ)
    print(render_record(ruling))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
