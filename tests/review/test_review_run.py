# ABOUTME: One worktree's review wait ends on that worktree's own launch and nothing else (OS#864, OS#868).
# ABOUTME: A stub process table stands in for deaths, reused pids and reboots; real stubs run the launcher.

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from oversteward.review_capture import (
    EXIT_BLIND,
    EXIT_STILL_RUNNING,
    EXIT_STOP,
    EXIT_VERDICT,
    check_capture,
    run_git,
)
from oversteward.review_run import (
    LAUNCH_GRACE_S,
    WAIT_COULD_NOT_LOOK,
    WAIT_DEADLINE,
    WAIT_DIED,
    WAIT_FINISHED,
    WAIT_WORKTREE_GONE,
    EndNotRecordedError,
    Host,
    Launch,
    LaunchRefusedError,
    Process,
    Run,
    launch,
    reviewer_command,
    running,
    wait,
)

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "review" / "review_run.py"
CHECK = SCRIPT.with_name("check_verdict_capture.py")
VERDICT = "```reviewer-verdict\nverdict: PASS\nfindings: 0\ntokens: 1200\n```\n"


class Machine:
    """A stub ``/proc`` whose processes and boot the test decides."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.reboot("boot-1")

    @property
    def host(self) -> Host:
        return Host(self.root)

    def reboot(self, boot: str) -> None:
        path = self.root / "sys/kernel/random/boot_id"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{boot}\n", encoding="ascii")

    def start(self, pid: int, started: int = 500, state: str = "S") -> Process:
        fields = [state, *["0"] * 18, str(started), "0", "0"]
        (self.root / str(pid)).mkdir(exist_ok=True)
        stat = f"{pid} (claude (x) y) {' '.join(fields)}\n"
        (self.root / str(pid) / "stat").write_text(stat, encoding="utf-8")
        return Process(pid, started)

    def end(self, pid: int) -> None:
        (self.root / str(pid) / "stat").unlink()


class Clock:
    """Time that passes only when a wait sleeps, with an event to fire on the way."""

    def __init__(self, at: float = 0, event=lambda: None) -> None:
        self.now = 0.0
        self._at, self._event = at, event

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        assert seconds > 0, "the wait slept on past its deadline"
        before, self.now = self.now, self.now + seconds
        if before < self._at <= self.now:
            self._event()


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    return Machine(tmp_path / "proc")


def _worktree(tmp_path: Path, name: str = "dispatch-1") -> Path:
    path = tmp_path / name
    path.mkdir()
    (path / ".review-input.md").write_text("the input\n", encoding="utf-8")
    return path


def _record(this: Launch, *processes: Process, exit_code: int | None = None, boot="boot-1") -> None:
    fields = [{"pid": p.pid, "started": p.started} for p in processes]
    this.record.write_text(
        json.dumps({"boot_id": boot, "processes": fields, "exit_code": exit_code}),
        encoding="utf-8",
    )


def _wait(this: Launch, machine: Machine, clock: Clock | None = None, timeout: float = 540) -> int:
    clock = clock or Clock()
    return wait(this, timeout=timeout, host=machine.host, clock=clock, sleep=clock.sleep)[0]


class TestTheWait:
    def test_another_worktrees_reviewer_ending_does_not_release_it(self, tmp_path, machine) -> None:
        """OS#864: two agents reviewed at once, and one's end was read as the other's."""
        mine, theirs = (Launch(_worktree(tmp_path, n), 1) for n in ("dispatch-1", "dispatch-2"))
        _record(mine, machine.start(100))
        _record(theirs, machine.start(200))

        def they_finish() -> None:
            machine.end(200)
            _record(theirs, Process(200, 500), exit_code=0)

        clock = Clock(30, they_finish)
        assert _wait(mine, machine, clock) == WAIT_DEADLINE
        assert clock.now == 540
        assert _wait(theirs, machine) == WAIT_FINISHED

    @pytest.mark.parametrize("earlier", [Launch(Path(), 1), Launch(Path(), 2)])
    def test_an_earlier_launchs_record_does_not_end_it(self, tmp_path, machine, earlier) -> None:
        """OS#868: a name left by an earlier run ended the next wait at once."""
        worktree = _worktree(tmp_path)
        _record(Launch(worktree, earlier.round), exit_code=0)
        _record(Launch(worktree, 2, relaunch=True), machine.start(100))
        assert _wait(Launch(worktree, 2, relaunch=True), machine) == WAIT_DEADLINE

    def test_it_ends_when_the_reviewer_does(self, tmp_path, machine) -> None:
        this = Launch(_worktree(tmp_path), 1)
        _record(this, machine.start(100))
        clock = Clock(30, lambda: _record(this, Process(100, 500), exit_code=0))
        assert _wait(this, machine, clock) == WAIT_FINISHED
        assert clock.now == 30

    def test_a_removed_worktree_ends_it(self, tmp_path, machine) -> None:
        """OS#747: teardown removed the file's directory, and a wait outlived it by 35 hours."""
        this = Launch(_worktree(tmp_path), 1)
        _record(this, machine.start(100))

        def torn_down() -> None:
            for path in this.worktree.iterdir():
                path.unlink()
            this.worktree.rmdir()

        clock = Clock(30, torn_down)
        assert _wait(this, machine, clock) == WAIT_WORKTREE_GONE
        assert clock.now == 30

    def test_a_killed_reviewer_ends_it(self, tmp_path, machine) -> None:
        this = Launch(_worktree(tmp_path), 1)
        _record(this, machine.start(100), machine.start(101))
        clock = Clock(30, lambda: (machine.end(100), machine.end(101)))
        assert _wait(this, machine, clock) == WAIT_DIED
        assert clock.now == 30

    @pytest.mark.parametrize("survivor", [100, 101])
    def test_either_recorded_process_keeps_it_waiting(self, tmp_path, machine, survivor) -> None:
        """A reviewer outlives a launcher that was killed, and the launcher writes the end."""
        this = Launch(_worktree(tmp_path), 1)
        _record(this, machine.start(100), machine.start(101))
        machine.end(201 - survivor)
        assert _wait(this, machine) == WAIT_DEADLINE

    def test_a_launch_that_never_came_is_could_not_look(self, tmp_path, machine) -> None:
        clock = Clock()
        assert _wait(Launch(_worktree(tmp_path), 1), machine, clock) == WAIT_COULD_NOT_LOOK
        assert clock.now == LAUNCH_GRACE_S

    def test_a_launch_still_starting_is_allowed_for(self, tmp_path, machine) -> None:
        this = Launch(_worktree(tmp_path), 1)
        clock = Clock(10, lambda: _record(this, machine.start(100)))
        assert _wait(this, machine, clock) == WAIT_DEADLINE

    def test_the_last_sleep_stops_at_the_deadline(self, tmp_path, machine) -> None:
        this = Launch(_worktree(tmp_path), 1)
        _record(this, machine.start(100))
        clock = Clock()
        assert _wait(this, machine, clock, timeout=7) == WAIT_DEADLINE
        assert clock.now == 7

    @pytest.mark.parametrize("content", [b"{}", b"", b"\xff\xfe", b"\x80"])
    def test_an_unreadable_record_is_could_not_look(self, tmp_path, machine, content) -> None:
        this = Launch(_worktree(tmp_path), 1)
        this.record.write_bytes(content)
        assert _wait(this, machine) == WAIT_COULD_NOT_LOOK

    def test_every_way_it_ends_has_its_own_exit_code(self) -> None:
        codes = [WAIT_FINISHED, WAIT_COULD_NOT_LOOK, WAIT_DIED, WAIT_WORKTREE_GONE, WAIT_DEADLINE]
        assert len(set(codes)) == 5 and 1 not in codes


class TestWhoIsRunning:
    """What a pid proves, for the wait and the capture check alike."""

    @pytest.mark.parametrize(
        "after",
        [
            pytest.param(lambda m: m.end(100), id="killed"),
            pytest.param(lambda m: m.start(100, started=900), id="pid-reused"),
            pytest.param(lambda m: m.start(100, state="Z"), id="zombie"),
            pytest.param(lambda m: m.reboot("boot-2"), id="rebooted-same-pid-and-ticks"),
        ],
    )
    def test_a_reviewer_that_is_gone_is_not_running(self, tmp_path, machine, after) -> None:
        this = Launch(_worktree(tmp_path), 1)
        _record(this, machine.start(100))
        assert running(this.worktree, host=machine.host) == [this.record.name]
        after(machine)
        assert running(this.worktree, host=machine.host) == []
        assert _wait(this, machine) == WAIT_DIED

    def test_it_reads_this_machines_own_process_table(self) -> None:
        me = Host().process(os.getpid())
        assert me is not None and Host().process(os.getpid()) == me
        assert Host().is_live(Run(Host().boot_id(), (me,)))
        assert Host().process(2**22 + 1) is None


@pytest.fixture
def reviewed(tmp_path: Path) -> Path:
    """An author's worktree with a reviewer's scratch copy, and an empty capture."""
    primary = tmp_path / "primary"
    primary.mkdir()

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(primary), *args], check=True, capture_output=True)

    git("init", "-q", "-b", "master")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "T")
    (primary / "code.py").write_text("A = 1\n", encoding="utf-8")
    git("add", "code.py")
    git("commit", "-qm", "base")
    worktree = tmp_path / "dispatch-1"
    git("worktree", "add", "-q", "--detach", str(worktree))
    git("worktree", "add", "-q", "--detach", f"{worktree}.review")
    Path(f"{worktree}.review/code.py").write_text("A = 2\n", encoding="utf-8")
    (worktree / ".review-verdict-1.md").write_text("", encoding="utf-8")
    return worktree


class TestTheCaptureCheck:
    def _check(self, worktree: Path, machine: Machine, teardown: Mock):
        return check_capture(
            worktree / ".review-verdict-1.md", git=run_git, teardown=teardown, host=machine.host
        )

    def test_a_running_reviewers_copy_is_left_alone(self, reviewed, machine) -> None:
        """The other worktree's launch has finished, which must not count for this one."""
        other = reviewed.with_name("dispatch-2")
        other.mkdir()
        _record(Launch(other, 1), exit_code=0)
        _record(Launch(reviewed, 1), machine.start(100))
        teardown = Mock(return_value=0)
        outcome = self._check(reviewed, machine, teardown)
        assert outcome.code == EXIT_STILL_RUNNING, outcome.message
        assert Path(f"{reviewed}.review/code.py").read_text(encoding="utf-8") == "A = 2\n"
        assert not (reviewed / ".review-verdict-1.blind.md").exists()
        teardown.assert_not_called()

    def test_a_later_launch_running_also_holds_an_earlier_capture(self, reviewed, machine) -> None:
        """Every round in a worktree uses the one scratch copy."""
        _record(Launch(reviewed, 1), exit_code=0)
        _record(Launch(reviewed, 1, relaunch=True), machine.start(100))
        teardown = Mock(return_value=0)
        assert self._check(reviewed, machine, teardown).code == EXIT_STILL_RUNNING
        teardown.assert_not_called()

    @pytest.mark.parametrize("ending", ["killed", "rebooted", "finished"])
    def test_a_reviewer_that_ended_with_nothing_is_a_blind_round(
        self, reviewed, machine, ending
    ) -> None:
        this = Launch(reviewed, 1)
        _record(this, machine.start(100), exit_code=0 if ending == "finished" else None)
        if ending == "killed":
            machine.end(100)
        if ending == "rebooted":
            machine.reboot("boot-2")
        teardown = Mock(return_value=0)
        outcome = self._check(reviewed, machine, teardown)
        assert outcome.code == EXIT_BLIND, outcome.message
        teardown.assert_called_once()

    def test_a_launch_that_left_no_record_is_judged_as_before(self, reviewed, machine) -> None:
        """The launch lines other sessions already hold write no run record."""
        teardown = Mock(return_value=0)
        assert self._check(reviewed, machine, teardown).code == EXIT_BLIND
        teardown.assert_called_once()
        (reviewed / ".review-verdict-1.md").write_text(VERDICT, encoding="utf-8")
        assert self._check(reviewed, machine, teardown).code == EXIT_VERDICT

    def test_an_unreadable_record_stops_and_removes_nothing(self, reviewed, machine) -> None:
        Launch(reviewed, 1).record.write_text("", encoding="utf-8")
        teardown = Mock(return_value=0)
        outcome = self._check(reviewed, machine, teardown)
        assert outcome.code == EXIT_STOP and "delete it" in outcome.message
        teardown.assert_not_called()


def _stub(source: str) -> list[str]:
    return [sys.executable, "-c", source]


class TestTheLaunch:
    def test_it_records_both_processes_while_the_reviewer_runs(self, tmp_path) -> None:
        this = Launch(_worktree(tmp_path), 1)
        seen = tmp_path / "seen.json"
        code = launch(
            this,
            _stub(
                "import pathlib, sys, time\n"
                "asked = sys.stdin.read()\n"  # ends once the launcher has recorded both
                f"record = pathlib.Path({str(this.record)!r}).read_text()\n"
                f"pathlib.Path({str(seen)!r}).write_text(record)\n"
                "print(asked, end='')\n"
                "sys.exit(7)\n"
            ),
            checkout=tmp_path,
        )
        assert code == 7
        during = json.loads(seen.read_text(encoding="utf-8"))
        assert during["exit_code"] is None
        assert [p["pid"] for p in during["processes"]][0] == os.getpid()
        assert len(during["processes"]) == 2
        assert json.loads(this.record.read_text(encoding="utf-8"))["exit_code"] == 7
        assert this.envelope.read_text(encoding="utf-8") == (
            f"Read {this.worktree}/.review-input.md and return your verdict.\n"
        )
        assert wait(this, timeout=0)[0] == WAIT_FINISHED

    def test_a_second_launch_never_reuses_the_first_ones_record(self, tmp_path) -> None:
        this = Launch(_worktree(tmp_path), 1)
        launch(this, _stub("print('first')"), checkout=tmp_path)
        before = this.record.read_bytes()
        with pytest.raises(LaunchRefusedError, match="--relaunch"):
            launch(this, _stub("print('second')"), checkout=tmp_path)
        assert this.record.read_bytes() == before
        assert this.envelope.read_text(encoding="utf-8") == "first\n"
        assert launch(Launch(this.worktree, 1, True), _stub(""), checkout=tmp_path) == 0
        assert not list(this.worktree.glob("*draft*"))

    def test_it_refuses_beside_a_running_reviewer(self, tmp_path, machine) -> None:
        worktree = _worktree(tmp_path)
        _record(Launch(worktree, 1), machine.start(100))
        second = Launch(worktree, 2)
        with pytest.raises(LaunchRefusedError, match="still running"):
            launch(second, _stub(""), checkout=tmp_path, host=machine.host)
        assert not second.record.exists() and not second.envelope.exists()

    def test_it_refuses_beside_a_record_it_cannot_read(self, tmp_path) -> None:
        worktree = _worktree(tmp_path)
        Launch(worktree, 1).record.write_text("{}", encoding="utf-8")
        with pytest.raises(LaunchRefusedError, match="delete it"):
            launch(Launch(worktree, 2), _stub(""), checkout=tmp_path)
        assert not Launch(worktree, 2).record.exists()

    def test_an_envelope_it_cannot_open_starts_no_reviewer(self, tmp_path) -> None:
        this = Launch(_worktree(tmp_path), 1)
        this.envelope.mkdir()
        with pytest.raises(LaunchRefusedError, match="could not write"):
            launch(this, _stub(""), checkout=tmp_path)

    @pytest.mark.parametrize("reopened", [False, True])
    def test_a_reviewer_that_ran_is_never_called_unlaunched(self, tmp_path, reopened) -> None:
        """A record that cannot be written neither starves the reviewer nor hides its end."""
        this = Launch(_worktree(tmp_path), 1)

        class Sealing(Host):
            """Makes the worktree read-only just before the reviewer's pid is recorded."""

            def process(self, pid: int) -> Process | None:
                if pid != os.getpid():
                    this.worktree.chmod(0o555)
                return super().process(pid)

        reopen = f"import os; os.chmod({str(this.worktree)!r}, 0o755)\n" if reopened else ""
        stub = _stub("import sys; print(sys.stdin.read(), end='')\n" + reopen)
        try:
            if reopened:
                assert launch(this, stub, checkout=tmp_path, host=Sealing()) == 0
            else:
                with pytest.raises(EndNotRecordedError, match="exited 0"):
                    launch(this, stub, checkout=tmp_path, host=Sealing())
        finally:
            this.worktree.chmod(0o755)
        assert "return your verdict" in this.envelope.read_text(encoding="utf-8")

    def test_it_refuses_without_an_assembled_input(self, tmp_path) -> None:
        this = Launch(_worktree(tmp_path), 1)
        (this.worktree / ".review-input.md").unlink()
        with pytest.raises(LaunchRefusedError, match="assemble"):
            launch(this, _stub(""), checkout=tmp_path)
        assert not this.record.exists()

    def test_a_reviewer_that_cannot_start_is_recorded_as_ended(self, tmp_path) -> None:
        this = Launch(_worktree(tmp_path), 1)
        with pytest.raises(LaunchRefusedError, match="could not be started"):
            launch(this, [str(tmp_path / "absent")], checkout=tmp_path)
        assert wait(this, timeout=0)[0] == WAIT_FINISHED


class TestTheScript:
    def _run(self, *args: str, path: str | None = None) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, **({"PATH": path} if path else {})}
        # Set in every reviewer's own environment, where this suite also runs.
        env.pop("CLAUDE_CODE_DISABLE_BACKGROUND_TASKS", None)
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env
        )

    def test_launch_wait_and_check_agree_on_one_review(self, tmp_path) -> None:
        """The reviewer is a stub ``claude`` that reports how it was called."""
        worktree = _worktree(tmp_path)
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        stub = bin_dir / "claude"
        stub.write_text(
            f"#!{sys.executable}\nimport json, os, sys\n"
            "print(json.dumps({'argv': sys.argv[1:], 'cwd': os.getcwd(),\n"
            "  'foreground': os.environ.get('CLAUDE_CODE_DISABLE_BACKGROUND_TASKS')}))\n",
            encoding="utf-8",
        )
        stub.chmod(0o755)
        where = ["--worktree", str(worktree), "--round", "1"]
        done = self._run("launch", *where, "--primary", "/p", path=str(bin_dir))
        assert done.returncode == 0, done.stderr
        called = json.loads((worktree / ".review-round-1.json").read_text(encoding="utf-8"))
        assert called["argv"] == reviewer_command(Path("/p"))[1:]
        assert called["foreground"] == "1"
        assert called["cwd"] == str(SCRIPT.parents[2])
        assert self._run("wait", *where).returncode == WAIT_FINISHED
        again = self._run("launch", *where, "--primary", "/p", path=str(bin_dir))
        assert again.returncode == 2 and "NOT LAUNCHED" in again.stderr
        assert "Traceback" not in again.stderr
        stub.write_text(f"#!{sys.executable}\nraise SystemExit(9)\n", encoding="utf-8")
        assert again.stderr.count("--relaunch") == 1
        failed = self._run("launch", *where, "--relaunch", "--primary", "/p", path=str(bin_dir))
        assert failed.returncode == 3 and "exited 9" in failed.stdout

    def test_a_review_whose_end_was_not_recorded_has_its_own_exit(self, tmp_path) -> None:
        worktree = _worktree(tmp_path)
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        stub = bin_dir / "claude"
        stub.write_text(
            f"#!{sys.executable}\nimport os, sys\nsys.stdin.read()\nprint('verdict')\n"
            f"os.chmod({str(worktree)!r}, 0o555)\n",
            encoding="utf-8",
        )
        stub.chmod(0o755)
        where = ["--worktree", str(worktree), "--round", "1", "--primary", "/p"]
        try:
            done = self._run("launch", *where, path=str(bin_dir))
        finally:
            worktree.chmod(0o755)
        assert done.returncode == 4, done.stderr
        assert "NOT RECORDED" in done.stderr and "NOT LAUNCHED" not in done.stderr
        assert (worktree / ".review-round-1.json").read_text(encoding="utf-8") == "verdict\n"

    def test_the_reviewer_command_is_the_headless_opus_reviewer(self) -> None:
        line = " ".join(reviewer_command(Path("/p")))
        assert line == (
            "claude -p --agent adversarial-reviewer --model opus --add-dir /p --output-format json"
        )

    def test_a_deadline_and_a_live_check_exit_five(self, reviewed) -> None:
        this = Launch(reviewed, 1)
        me = Host().process(os.getpid())
        assert me is not None
        _record(this, me, boot=Host().boot_id())
        waited = self._run("wait", "--worktree", str(reviewed), "--round", "1", "--timeout", "1.5")
        assert waited.returncode == WAIT_DEADLINE, waited.stderr
        assert "after 1.5 s" in waited.stdout
        checked = subprocess.run(
            [sys.executable, str(CHECK), str(reviewed / ".review-verdict-1.md")],
            capture_output=True,
            text=True,
        )
        assert checked.returncode == EXIT_STILL_RUNNING
        assert "STILL RUNNING" in checked.stderr
        assert Path(f"{reviewed}.review").is_dir()
