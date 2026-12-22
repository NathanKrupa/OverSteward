# ABOUTME: Launches the adversarial reviewer for one worktree and waits for that launch, never another's.
# ABOUTME: The launch keeps a run record in the worktree: which processes run it, and their exit code.

"""One sanctioned way to launch the reviewer and to wait for it (OS#864, OS#868).

A dispatch agent used to invent its own wait: a match on a process name, which
another agent's reviewer satisfied, or a done-file in the shared scratchpad,
which an earlier run's file satisfied. Either way the capture was checked while
the reviewer still worked, a blind round was recorded, and its scratch copy was
removed beneath it.

Here the launch owns a **run record**, ``.review-round-<N>[-relaunch].run.json``,
inside the reviewed worktree. It names the launching process and the reviewer
by pid, start time and boot, and gains ``exit_code`` when the reviewer ends:

- it lives in the worktree, so no other agent's review can touch it and it goes
  when the worktree goes;
- it is named by round and launch and created exclusively, so a launch never
  reuses an earlier one's record;
- a pid counts only with its start time, on the same boot, so a reused pid or a
  restarted machine reads as a reviewer that died, never as one still running.

:func:`wait` ends on the exit code, on the processes ending without one, on the
worktree disappearing, or on its deadline. :func:`running` is what
``check_verdict_capture.py`` asks before it treats a capture as blind. A review
launched without this module leaves no record and is reported by neither.

The launch also lists the worktree before the reviewer starts and after it ends,
and records what differs. :func:`trace` is the sentence the capture check prints
about that (OS#460); it never changes an exit code.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess  # nosec B404 - fixed reviewer argv, no shell
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from oversteward.review_trace import differences, listing

REVIEW_INPUT = ".review-input.md"
RUN_GLOB = ".review-round-*.run.json"

#: Exit codes of ``review_run.py wait``. 1 is left to a crash.
WAIT_FINISHED = 0
WAIT_COULD_NOT_LOOK = 2
WAIT_DIED = 3
WAIT_WORKTREE_GONE = 4
WAIT_DEADLINE = 5

#: How long a wait allows a launch started in the background to write its record.
LAUNCH_GRACE_S = 60.0
POLL_S = 5.0

#: Takes the background parameter off the reviewer's Bash tool, so its mutation
#: loop cannot outlive the headless turn and leave a mutant behind (OS#682).
FOREGROUND_ONLY = {"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1"}


class LaunchRefusedError(Exception):
    """The reviewer was not started."""


class EndNotRecordedError(Exception):
    """The reviewer ran to its end, and its exit code could not be written down."""


class UnreadableRunError(Exception):
    """A run record exists and cannot be read, so whether it runs is unknown."""


@dataclass(frozen=True)
class Process:
    """A pid and its start time in clock ticks since boot; a reused pid has another."""

    pid: int
    started: int


@dataclass(frozen=True)
class Run:
    """The record of one launch. ``exit_code`` is None until the reviewer ends.

    ``left_behind`` names what differs in the worktree afterwards; None means that
    was not measured.
    """

    boot_id: str
    processes: tuple[Process, ...]
    exit_code: int | None = None
    left_behind: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Host:
    """This machine's process table, read from ``proc``."""

    proc: Path = Path("/proc")

    def boot_id(self) -> str:
        return (self.proc / "sys/kernel/random/boot_id").read_text(encoding="ascii").strip()

    def process(self, pid: int) -> Process | None:
        """The live process holding ``pid``; None when there is none, or a zombie."""
        try:
            stat = (self.proc / str(pid) / "stat").read_text(encoding="utf-8", errors="replace")
        except (FileNotFoundError, ProcessLookupError):
            return None
        # The command name is in parentheses and may hold spaces or a ")".
        state, *rest = stat.rpartition(")")[2].split()
        return None if state in ("Z", "X") else Process(pid, int(rest[18]))

    def is_live(self, run: Run) -> bool:
        return run.boot_id == self.boot_id() and any(
            self.process(process.pid) == process for process in run.processes
        )


@dataclass(frozen=True)
class Launch:
    """One launch of the reviewer: a worktree, a review round, and whether it is the relaunch."""

    worktree: Path
    round: int
    relaunch: bool = False

    @property
    def _stem(self) -> str:
        return f".review-round-{self.round}{'-relaunch' if self.relaunch else ''}"

    @property
    def record(self) -> Path:
        return self.worktree / f"{self._stem}.run.json"

    @property
    def envelope(self) -> Path:
        return self.worktree / f"{self._stem}.json"


def reviewer_command(primary: Path) -> list[str]:
    """The headless reviewer, granted the checkout that holds the worktree."""
    return [
        "claude", "-p", "--agent", "adversarial-reviewer", "--model", "opus",
        "--add-dir", str(primary), "--output-format", "json",
    ]  # fmt: skip


def launch(
    this: Launch, command: Sequence[str], *, checkout: Path, host: Host | None = None
) -> int:
    """Run the reviewer from ``checkout`` to its end and return its exit code.

    Its one instruction names the worktree's review input and nothing else: an
    author who words the prompt can degrade the review without anyone seeing.
    """
    host = host or Host()
    review_input = this.worktree / REVIEW_INPUT
    if not review_input.is_file():
        raise LaunchRefusedError(f"there is no {review_input}; assemble the input first")
    try:
        live = running(this.worktree, host=host)
    except UnreadableRunError as exc:
        raise LaunchRefusedError(str(exc)) from exc
    if live:
        raise LaunchRefusedError(f"a reviewer is still running here ({', '.join(live)})")
    launcher = host.process(os.getpid())
    run = Run(host.boot_id(), (launcher,) if launcher else ())
    try:
        _write(this.record, run, exclusive=True)
        out = this.envelope.open("wb")
    except FileExistsError as exc:
        raise LaunchRefusedError(
            f"{this.record.name} exists, so this launch already ran: check its capture. A "
            "blind one is relaunched with --relaunch"
        ) from exc
    except OSError as exc:
        raise LaunchRefusedError(f"could not write in {this.worktree}: {exc}") from exc
    before = listing(this.worktree)
    with out:
        try:
            reviewer = subprocess.Popen(  # nosec B603 - fixed argv, no shell
                command,
                stdin=subprocess.PIPE,
                stdout=out,
                cwd=checkout,
                env={**os.environ, **FOREGROUND_ONLY},
            )
        except OSError as exc:
            _write(this.record, replace(run, exit_code=127))
            raise LaunchRefusedError(f"the reviewer could not be started: {exc}") from exc
        # The reviewer is recorded too: it can outlive a launcher that is killed.
        # Failing to add it must not leave a started reviewer without its instruction.
        child = host.process(reviewer.pid)
        with contextlib.suppress(OSError):
            _write(this.record, replace(run, processes=(*run.processes, *filter(None, [child]))))
        reviewer.communicate(f"Read {review_input} and return your verdict.\n".encode())
    after = listing(this.worktree)
    left = None if before is None or after is None else tuple(differences(before, after))
    try:
        _write(this.record, replace(run, exit_code=reviewer.returncode, left_behind=left))
    except OSError as exc:
        raise EndNotRecordedError(
            f"the reviewer exited {reviewer.returncode}, but {this.record.name} could not be "
            f"written: {exc}"
        ) from exc
    return reviewer.returncode


def running(worktree: Path, *, host: Host | None = None) -> list[str]:
    """The records in ``worktree`` whose reviewer has not finished and is still alive."""
    host = host or Host()
    records = sorted(worktree.glob(RUN_GLOB))
    return [record.name for record in records if _is_running(record, host)]


def trace(this: Launch) -> str:
    """What differs in the worktree since this launch began, or why nobody can say."""
    try:
        run = _read(this.record)
    except UnreadableRunError as exc:
        return f"not measured: {exc}."
    if run is None or run.left_behind is None:
        return f"not measured: no listing of {this.worktree} was recorded for this launch."
    if not run.left_behind:
        return (
            f"nothing compared in {this.worktree} changed while the reviewer ran: its commit, "
            "its branch, and each path git lists. Not compared: what an ignored file holds, or "
            "a file added inside an untracked or ignored directory that was already there."
        )
    return (
        f"{len(run.left_behind)} difference(s) in {this.worktree} since the reviewer "
        f"started: {'; '.join(run.left_behind)}. Remove or restore each one you did not "
        "make yourself before you run a gate or push."
    )


def wait(
    this: Launch,
    *,
    timeout: float,
    host: Host | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[int, str]:
    """Block until this launch ends or ``timeout`` seconds pass: (exit code, sentence)."""
    host = host or Host()
    start = clock()
    while True:
        outcome = _outcome(this, host, waited=clock() - start)
        if outcome is not None:
            return outcome
        left = timeout - (clock() - start)
        if left <= 0:
            return (WAIT_DEADLINE, f"no end after {timeout:g} s; run the same wait again.")
        sleep(min(POLL_S, left))


def _outcome(this: Launch, host: Host, *, waited: float) -> tuple[int, str] | None:
    """How this launch ended, or None while it still may."""
    if not this.worktree.is_dir():
        return (WAIT_WORKTREE_GONE, f"{this.worktree} does not exist, so nothing can end here.")
    try:
        if _is_running(this.record, host):
            return None
        run = _read(this.record)
    except UnreadableRunError as exc:
        return (WAIT_COULD_NOT_LOOK, str(exc))
    if run is None:
        if waited < LAUNCH_GRACE_S:
            return None
        return (WAIT_COULD_NOT_LOOK, f"no launch wrote {this.record.name}.")
    if run.exit_code is None:
        return (WAIT_DIED, "the reviewer ended without recording an exit code; check its capture.")
    return (WAIT_FINISHED, f"the reviewer exited {run.exit_code}; check its capture.")


def _is_running(record: Path, host: Host) -> bool:
    run = _read(record)
    return run is not None and run.exit_code is None and host.is_live(run)


def _read(record: Path) -> Run | None:
    """The record, or None when there is none."""
    try:
        content = record.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise UnreadableRunError(f"could not read {record}: {exc}") from exc
    try:
        fields = json.loads(content)
        processes = tuple(Process(p["pid"], p["started"]) for p in fields["processes"])
        left = fields.get("left_behind")
        left = None if left is None else tuple(str(phrase) for phrase in left)
        return Run(fields["boot_id"], processes, fields["exit_code"], left)
    except (ValueError, KeyError, TypeError) as exc:
        raise UnreadableRunError(
            f"{record} is not a run record; delete it once no reviewer runs in this worktree"
        ) from exc


def _write(record: Path, run: Run, *, exclusive: bool = False) -> None:
    """Put the record in place whole and flushed, so neither a reader nor a power cut sees half.

    ``exclusive`` raises FileExistsError instead of replacing a record.
    """
    draft = record.with_name(f"{record.name.removesuffix('.json')}.{os.getpid()}.draft.json")
    with draft.open("w", encoding="utf-8") as out:
        json.dump(asdict(run), out)
        out.flush()
        os.fsync(out.fileno())
    if not exclusive:
        draft.replace(record)
        return
    try:
        record.hardlink_to(draft)
    finally:
        draft.unlink()
