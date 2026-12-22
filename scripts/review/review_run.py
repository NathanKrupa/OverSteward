#!/usr/bin/env python3
# ABOUTME: Launches the adversarial reviewer for one worktree, and waits for that launch with a deadline.
# ABOUTME: Thin shell over oversteward.review_run — parse argv, print, pick an exit code.

"""The one sanctioned way to launch the reviewer and to wait for it (OS#864).

    scripts/review/review_run.py launch --worktree <W> --primary <P> --round 1
    scripts/review/review_run.py wait   --worktree <W> --round 1 [--timeout 540]

``launch`` runs to the reviewer's end, so call it with ``run_in_background:
true``. It writes the JSON envelope to ``<W>/.review-round-<N>.json`` and its
run record beside it; ``--relaunch`` names the one relaunch of a blind round.
It exits 0 when the reviewer did, 3 when the reviewer exited non-zero, 2 when
none was started, and 4 when one ran to its end but the record of that could not
be written: its envelope stands, so capture and check it.

``wait`` exits:

* ``0`` — the reviewer ended. Capture its result and check it.
* ``2`` — could not look: no launch wrote a record, or it cannot be read.
* ``3`` — the reviewer died without recording its end (killed, or the machine
  restarted). Capture and check just the same: an empty result is a blind round.
* ``4`` — the worktree does not exist.
* ``5`` — the deadline passed with the reviewer still running: wait again.

``1`` is never returned on purpose: it is what a crash exits with.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

CHECKOUT = Path(__file__).resolve().parents[2]

# Resolve the package from THIS checkout's `src/`, ahead of whatever the shared
# venv's editable install points at. Same reasoning as assemble_review_input.py.
sys.path.insert(0, str(CHECKOUT / "src"))  # noqa: STRUCT-010

from oversteward.review_run import (  # noqa: E402
    EndNotRecordedError,
    Launch,
    LaunchRefusedError,
    launch,
    reviewer_command,
    wait,
)

GATE = "review-run:"
EXIT_REFUSED = 2
EXIT_REVIEWER_FAILED = 3
EXIT_END_NOT_RECORDED = 4


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="review_run.py")
    verbs = parser.add_subparsers(dest="verb", required=True)
    launcher = verbs.add_parser("launch", help="run the reviewer to its end")
    launcher.add_argument("--primary", type=Path, required=True, help="the repo's primary checkout")
    waiter = verbs.add_parser("wait", help="block until that launch ends")
    waiter.add_argument("--timeout", type=float, default=540.0, help="seconds (default 540)")
    for verb in (launcher, waiter):
        verb.add_argument("--worktree", type=Path, required=True, help="the author's worktree")
        verb.add_argument("--round", type=int, required=True)
        verb.add_argument("--relaunch", action="store_true", help="the relaunch of a blind round")
    args = parser.parse_args(argv)
    this = Launch(args.worktree.absolute(), args.round, args.relaunch)
    if args.verb == "wait":
        code, message = wait(this, timeout=args.timeout)
        print(f"{GATE} {message}")
        return code
    try:
        code = launch(this, reviewer_command(args.primary.absolute()), checkout=CHECKOUT)
    except LaunchRefusedError as exc:
        print(f"{GATE} NOT LAUNCHED — {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except EndNotRecordedError as exc:
        print(f"{GATE} ENDED, NOT RECORDED — {exc}; check {this.envelope}", file=sys.stderr)
        return EXIT_END_NOT_RECORDED
    print(f"{GATE} the reviewer exited {code}; its envelope is {this.envelope}")
    return EXIT_REVIEWER_FAILED if code else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
