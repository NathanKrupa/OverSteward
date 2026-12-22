# ABOUTME: Judges a captured adversarial-review result and recovers the scratch copy of a blind round.
# ABOUTME: A result with no verdict fence certified nothing; its leftover mutants are recorded, restored, torn down.

"""The check a dev card runs on the reviewer's captured result (OS#682).

The reviewer runs headless (``claude -p``) and the process ends when its turn
ends. A reviewer that backgrounded its own mutation loop returned "still
running in the background", exit 0, no ``reviewer-verdict`` fence, and left a
live mutant in its ``<worktree>.review`` scratch copy. That launch was billed
and certified nothing: a **blind round**.

A capture taken while the reviewer still works has no fence either, and is not
one. While a run record in the worktree names a live reviewer
(:mod:`oversteward.review_run`), nothing is recorded, restored or removed
(OS#864). A review launched without a record is judged by its capture alone.

This module tells the two apart and, for a blind round, does the recovery in a
fixed order, each step only after the one before it held:

1. **record** the result and the scratch copy's status and diff beside the
   capture, as ``<capture>.blind.md``;
2. **restore** every path the copy lists from ``HEAD`` by content, or delete it
   where ``HEAD`` has no such path, refusing any path that passes through a
   symlink, and require a clean status afterwards;
3. **tear the copy down** through ``worktree_doctor.py``, which drops its bench
   databases after removing it.

The relaunch is the caller's, captured under the ``-relaunch`` name. Which
launch was blind is read from the capture's name, so re-running the check on
the same capture (after clearing a copy by hand) never counts a second launch.
The assembler is never re-run, so a blind round is not a review round.

Exit codes keep ``1`` free: an uncaught exception exits 1, and a crash must
never read as "relaunch".
"""

from __future__ import annotations

import re
import subprocess  # nosec B404 - fixed git and doctor argv, no shell
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from oversteward.review_run import Host, Launch, UnreadableRunError, running, trace
from oversteward.review_verdict import MalformedVerdictError, has_verdict_block, parse_verdict

EXIT_VERDICT = 0
EXIT_STOP = 2
EXIT_BLIND = 3
EXIT_SECOND_BLIND = 4
EXIT_STILL_RUNNING = 5

#: The reviewer's scratch copy is the author's worktree path plus this suffix
#: (`shared/agents/adversarial-reviewer.md`).
SCRATCH_SUFFIX = ".review"

#: The capture names the dev cards write: a round's capture, and its one relaunch.
CAPTURE_NAME = re.compile(r"^\.review-verdict-(?P<round>\d+)(?P<relaunch>-relaunch)?\.md$")

#: Runs git with the given arguments; stdout and stderr are captured as bytes.
Git = Callable[[list[str]], "subprocess.CompletedProcess[bytes]"]
#: Tears down ``scratch`` for the ``primary`` checkout; returns the doctor's exit code.
Teardown = Callable[[Path, Path], int]

DOCTOR = Path(__file__).resolve().parents[2] / "scripts" / "dev" / "worktree_doctor.py"

#: The doctor's ``DROP_UNCONFIRMED``: ``teardown`` removed the worktree but docker
#: did not confirm dropping a database it owned (OS#717). A test pins the two equal.
DOCTOR_DROP_UNCONFIRMED = 3


@dataclass(frozen=True)
class Outcome:
    """An exit code and the sentence that explains it."""

    code: int
    message: str


def run_git(args: list[str], *, executable: str = "git") -> subprocess.CompletedProcess[bytes]:
    """Git, never through a shell; an absent git is a failed call, not a traceback."""
    try:
        return subprocess.run([executable, *args], capture_output=True, check=False)  # nosec B603
    except OSError as exc:
        return subprocess.CompletedProcess(args, 127, b"", str(exc).encode())


def doctor_teardown(scratch: Path, primary: Path) -> int:
    """``worktree_doctor.py teardown`` — the only sanctioned removal of a worktree."""
    return subprocess.run(  # nosec B603 - fixed argv, no shell
        [sys.executable, str(DOCTOR), "teardown", str(scratch), "--repo", str(primary)],
        check=False,
    ).returncode


def check_capture(
    capture: Path,
    *,
    git: Git = run_git,
    teardown: Teardown = doctor_teardown,
    host: Host | None = None,
) -> Outcome:
    """Whether ``capture`` holds a verdict; for a blind round, the recovery's outcome."""
    named = CAPTURE_NAME.match(capture.name)
    if named is None:
        return Outcome(
            EXIT_STOP,
            f"{capture.name} is not a capture: expected .review-verdict-<N>.md "
            "or .review-verdict-<N>-relaunch.md in the author's worktree.",
        )
    try:
        text = capture.read_bytes().decode("utf-8", "replace")
    except OSError as exc:
        return Outcome(EXIT_STOP, f"could not read {capture}: {exc}")
    if has_verdict_block(text):
        try:
            verdict = parse_verdict(text)
        except MalformedVerdictError as exc:
            return Outcome(EXIT_STOP, f"the reviewer-verdict fence cannot be read: {exc}")
        return Outcome(EXIT_VERDICT, f"{verdict.verdict}, {verdict.findings} finding(s).")
    try:
        live = running(capture.parent, host=host)
    except UnreadableRunError as exc:
        return Outcome(EXIT_STOP, f"cannot tell whether the reviewer has finished: {exc}.")
    if live:
        return Outcome(
            EXIT_STILL_RUNNING,
            f"the reviewer has not finished ({', '.join(live)}). Nothing was recorded or "
            "removed: wait for it with review_run.py, then capture and check again.",
        )
    return _blind_round(capture, named, text, git=git, teardown=teardown)


def worktree_trace(capture: Path) -> str | None:
    """What the review behind ``capture`` left in the author's worktree; None if it is no capture."""
    named = CAPTURE_NAME.match(capture.name)
    if named is None:
        return None
    return trace(Launch(capture.parent, int(named["round"]), named["relaunch"] is not None))


def _blind_round(
    capture: Path, named: re.Match[str], text: str, *, git: Git, teardown: Teardown
) -> Outcome:
    worktree = capture.parent
    record = capture.with_name(capture.name.removesuffix(".md") + ".blind.md")
    scratch = worktree.with_name(worktree.name + SCRATCH_SUFFIX)
    state = _scratch_state(scratch, git) if scratch.exists() else None
    if scratch.exists() and state is None:
        return Outcome(EXIT_STOP, f"could not read the state of {scratch}; recover it by hand.")
    try:
        # Appended, never overwritten: a re-check after a hand repair must not
        # replace the diff the blind launch left behind.
        first = not record.exists()
        with record.open("a", encoding="utf-8") as out:
            out.write(_record(named, first, text, scratch, state))
    except OSError as exc:
        return Outcome(EXIT_STOP, f"could not write {record}: {exc}; nothing was restored.")
    if state is not None:
        refusal = _restore_and_tear_down(scratch, state[0], git=git, teardown=teardown)
        if refusal is not None:
            return Outcome(EXIT_STOP, f"{refusal} The blind round is recorded in {record}.")
    if named.group("relaunch"):
        return Outcome(
            EXIT_SECOND_BLIND,
            f"the relaunch for review round {named.group('round')} was blind too: stop the "
            f"pickup. Recorded in {record}.",
        )
    return Outcome(
        EXIT_BLIND,
        f"no reviewer-verdict fence: recorded in {record}. Record the launch's usage, then "
        "relaunch once on the same input; the round count is unchanged.",
    )


def _scratch_state(scratch: Path, git: Git) -> tuple[list[str], str] | None:
    """The paths the copy differs from HEAD in, and its readable status plus diff."""
    status = git(["-C", str(scratch), "status", "--porcelain", "-z", "--untracked-files=all"])
    diff = git(["-C", str(scratch), "diff", "HEAD"])
    if status.returncode != 0 or diff.returncode != 0:
        return None
    paths = _status_paths(status.stdout)
    listing = "\n".join(paths) or "(clean)"
    return paths, f"## Status\n\n{listing}\n\n## Diff against HEAD\n\n```diff\n" + (
        diff.stdout.decode("utf-8", "replace") + "```\n"
    )


def _status_paths(porcelain: bytes) -> list[str]:
    """Every path in ``git status --porcelain -z`` output, a rename's source included."""
    paths: list[str] = []
    fields = porcelain.decode("utf-8", "surrogateescape").split("\0")
    index = 0
    while index < len(fields) and fields[index]:
        entry = fields[index]
        paths.append(entry[3:])
        if entry[0] in "RC":
            index += 1
            paths.append(fields[index])
        index += 1
    return paths


def _record(
    named: re.Match[str],
    first: bool,
    text: str,
    scratch: Path,
    state: tuple[list[str], str] | None,
) -> str:
    copy = state[1] if state is not None else f"There was no scratch copy at {scratch}.\n"
    if state is not None and not state[0]:
        copy = f"The scratch copy at {scratch} was clean.\n"
    launch = "relaunch" if named.group("relaunch") else "launch"
    heading = (
        f"# Blind {launch} on review round {named.group('round')}"
        if first
        else "\n# Checked again"
    )
    return (
        f"{heading}\n\n## Result\n\n{text.strip() or '(empty)'}\n\n"
        f"## Scratch copy\n\n{scratch}\n\n{copy}"
    )


def _through_a_link(scratch: Path, path: str) -> bool:
    """Whether any directory between ``scratch`` and ``path`` is a symlink."""
    current = scratch
    for part in Path(path).parts[:-1]:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _restore_and_tear_down(
    scratch: Path, paths: list[str], *, git: Git, teardown: Teardown
) -> str | None:
    """Each path back to its HEAD bytes, then the doctor; the reason it stopped, or None.

    A write or a delete never follows a link: a path under a linked directory is
    refused before anything is touched, and a path that is itself a link is
    unlinked before HEAD's bytes are written, so nothing outside the copy changes.
    """
    linked = [path for path in paths if _through_a_link(scratch, path)]
    if linked:
        return f"{scratch} lists paths under a symlinked directory ({', '.join(linked)})."
    for path in paths:
        head = git(["-C", str(scratch), "show", f"HEAD:{path}"])
        target = scratch / path
        if target.is_symlink() or (target.is_file() and head.returncode != 0):
            target.unlink()
        if head.returncode == 0:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(head.stdout)
    after = git(["-C", str(scratch), "status", "--porcelain", "--untracked-files=all"])
    left = after.stdout.decode("utf-8", "replace").strip()
    if after.returncode != 0 or left:
        return f"{scratch} is still not clean after the restore ({left or 'status failed'})."
    primary = _primary_checkout(scratch, git)
    if primary is None:
        return f"could not name the primary checkout of {scratch}."
    code = teardown(scratch, primary)
    if code == DOCTOR_DROP_UNCONFIRMED:
        return (
            f"worktree_doctor.py teardown removed {scratch} but could not confirm dropping "
            f"its database (exit {code}); run `worktree_doctor.py sweep` to find it."
        )
    if code != 0:
        return f"worktree_doctor.py teardown {scratch} refused (exit {code})."
    return None


def _primary_checkout(scratch: Path, git: Git) -> Path | None:
    """The first ``worktree`` line of ``git worktree list --porcelain``."""
    listing = git(["-C", str(scratch), "worktree", "list", "--porcelain"])
    if listing.returncode != 0:
        return None
    for line in listing.stdout.decode("utf-8", "replace").splitlines():
        if line.startswith("worktree "):
            return Path(line.removeprefix("worktree "))
    return None
