# ABOUTME: The dispatch watchdog over a split run: dispatch-<n>-<suffix> siblings keep it watching (OS#883),
# ABOUTME: and a finished watch names the other dispatch worktrees the agent may have moved on to.

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from oversteward import dispatch_watchdog as wd
from tests.dispatch.test_dispatch_watchdog import (
    _commit,
    _drive,
    _load_cli,
    _reader,
    _touch,
    _worktree,
)


def _sibling(base: Path, suffix: str) -> Path:
    """A second worktree beside ``base``, made the way ``_worktree`` makes the first."""
    made = _worktree(base.parent / ".made" / suffix)
    target = base.with_name(f"{base.name}{suffix}")
    shutil.move(made, target)
    return target


def _idle(count: int) -> list:
    return [lambda: None] * count


def test_a_base_torn_down_beside_a_live_sibling_is_not_finished(tmp_path):
    """Part 1 merges at 10m; part 2 works on in the sibling until 100m."""
    base = _worktree(tmp_path)
    sibling = _sibling(base, "-apply")
    actions = [lambda: shutil.rmtree(base)]
    actions += [lambda i=i: _commit(sibling, f"c{i}") for i in range(8)]
    actions.append(lambda: shutil.rmtree(sibling))

    verdict, elapsed_min, progress = _drive(_reader(base), actions)

    assert verdict.status == "finished" and wd.exit_code(verdict) == 0
    assert elapsed_min == 100
    assert progress[1:] == ["moved: commit (dispatch-7-apply)"] * 8


def test_a_sibling_that_stops_moving_still_stalls(tmp_path):
    base = _worktree(tmp_path)
    _sibling(base, "-apply")

    verdict, elapsed_min, _ = _drive(_reader(base), [lambda: shutil.rmtree(base)])

    assert verdict.status == "stalled" and wd.exit_code(verdict) == 3
    assert elapsed_min == 70  # the teardown at 10m was the last movement


@pytest.mark.parametrize("signal", [".review-rounds", ".verify-marker"])
def test_a_siblings_files_are_movement(tmp_path, signal):
    base = _worktree(tmp_path)
    sibling = _sibling(base, "-apply")
    actions = [lambda i=i: _touch(sibling / signal, i + 1) for i in range(10)]
    actions += [lambda: (shutil.rmtree(base), shutil.rmtree(sibling))]

    verdict, elapsed_min, _ = _drive(_reader(base), actions)

    assert verdict.status == "finished" and elapsed_min == 110


def test_a_sibling_appearing_is_movement(tmp_path):
    base = _worktree(tmp_path)

    verdict, elapsed_min, progress = _drive(
        _reader(base), [*_idle(4), lambda: _sibling(base, "-apply")]
    )

    assert progress == ["moved: worktrees"]
    assert elapsed_min == 110


def test_a_sibling_alone_is_a_run_that_was_seen(tmp_path):
    """Armed after part 1 was already torn down."""
    base = _worktree(tmp_path)
    sibling = _sibling(base, "-apply")
    shutil.rmtree(base)

    verdict, elapsed_min, _ = _drive(_reader(base), [lambda: shutil.rmtree(sibling)])

    assert verdict.status == "finished" and elapsed_min == 10


@pytest.mark.parametrize("name", ["dispatch-7.review", "dispatch-7-x.baseline", "dispatch-70",
                                  "dispatch-70-x", "dispatch-8"])
def test_a_scratch_copy_or_another_number_does_not_keep_the_run_open(tmp_path, name):
    base = _worktree(tmp_path)
    base.with_name(name).mkdir()

    verdict, elapsed_min, _ = _drive(_reader(base), [lambda: shutil.rmtree(base)])

    assert verdict.status == "finished" and elapsed_min == 10


def test_the_other_live_dispatches_are_named_without_this_runs_own(tmp_path):
    base = _worktree(tmp_path)
    for name in ("dispatch-7-x", "dispatch-7.review", "dispatch-9.review", "dispatch-9",
                 "dispatch-70-y", "dispatch-notes", "session-1"):
        base.with_name(name).mkdir()
    base.with_name("dispatch-11").write_text("a file, not a worktree", encoding="utf-8")

    assert wd.other_dispatches(base) == ["dispatch-70-y", "dispatch-9"]


# --- what the finished line says ------------------------------------------------


def _finish(tmp_path: Path, capsys, others: list[str]) -> str:
    """Run the CLI over a worktree torn down at its first wait; return its last line."""
    base = _worktree(tmp_path)
    for name in others:
        base.with_name(name).mkdir()
    rc = _load_cli().main(
        ["o/r", "7", "--checkout", str(tmp_path / "checkout")],
        probe=lambda full_name, issue: "",
        sleeper=lambda seconds: shutil.rmtree(base),
    )
    assert rc == 0
    return capsys.readouterr().out.splitlines()[-1]


def test_a_finished_watch_names_the_worktree_the_agent_moved_on_to(tmp_path, capsys):
    line = _finish(tmp_path, capsys, ["dispatch-861"])
    assert line.startswith("finished: every dispatch worktree was torn down; still live")
    assert "dispatch-861." in line and "arm the watch with that number" in line


def test_a_finished_watch_with_nothing_else_live_does_not_claim_the_agent_ended(tmp_path, capsys):
    line = _finish(tmp_path, capsys, ["dispatch-861.review"])
    assert line.startswith("finished: ") and "dispatch-861" not in line
    assert "not proof that the agent did" in line
