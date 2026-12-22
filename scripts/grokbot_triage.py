#!/usr/bin/env python3
# ABOUTME: OUTER entrypoint for the grokbot sweep — open grokbot issues and Claude's open 3p tasks.
# ABOUTME: Thin: parse args, call the grokbot service, print; exit 0 measured, 1 unreadable, 2 none.

"""Which issues has Grokbot filed for a session, and has each had a verdict?

* **0** — measured: every dispatch target's open ``grokbot`` issues and
  Claude's open 3p tasks were read (zero included; a repository without the
  label holds none), or ``record`` posted its verdict.
* **1** — could not read: GitHub failed or returned a short read for any
  repository, the 3p task inbox could not be read, or a ``record`` write
  failed. Nothing read is reported.
* **2** — nothing to look at: the registry names no dispatch target, names
  one that does not exist, or names no threepio checkout. ``record`` also
  exits 2 on a verdict that does not verify, having written nothing.

Only issue numbers, task ids and titles are printed, never a body or a comment.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from oversteward.grokbot.crm import CrmNotConfigured, ThreepioInbox, crm_checkout_from_registry
from oversteward.grokbot.source import GithubGrokbot
from oversteward.grokbot.triage import (
    VERDICTS,
    GrokbotSource,
    GrokbotUnreadable,
    NotConfigured,
    TaskInbox,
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
    rec.add_argument("issue", help="The key the sweep printed, e.g. aigranthelper#3206")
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
    tasks: TaskInbox | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    registry = registry_loader()
    source = source if source is not None else GithubGrokbot()
    try:
        config = config_from_registry(registry)
        if args.command == "sweep":
            if tasks is None:
                tasks = ThreepioInbox(crm_checkout_from_registry(registry))
            print(render_sweep(sweep(config, source, tasks)), end="")
            return 0
        ruling = record(config, source, args.issue, args.verdict, args.ref)
    except (NotConfigured, CrmNotConfigured) as exc:
        return _fail(f"not configured — {exc}", EXIT_NOTHING_TO_LOOK_AT)
    except VerdictError as exc:
        return _fail(f"{exc}; nothing written", EXIT_NOTHING_TO_LOOK_AT)
    except GrokbotUnreadable as exc:
        return _fail(f"could not read — {exc}", EXIT_COULD_NOT_READ)
    print(render_record(ruling))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
