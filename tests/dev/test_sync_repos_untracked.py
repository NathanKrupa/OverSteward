# ABOUTME: sync_repos over real git checkouts that hold untracked files (OS#349).
# ABOUTME: They ride a fast-forward byte-identical; a collision or a needed reset changes nothing.

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tests.dev.test_sync_repos import sr

STRAY = b"stray\x00bytes\r\n, no trailing newline"


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _clone(origin: Path, dest: Path, *flags: str) -> Path:
    subprocess.run(
        ["git", "clone", "--quiet", *flags, origin.as_uri(), str(dest)],
        check=True,
        capture_output=True,
    )
    _git(dest, "config", "user.email", "sync@example.test")
    _git(dest, "config", "user.name", "Sync Test")
    _git(dest, "config", "core.hooksPath", str(dest / ".no-hooks"))
    return dest


def _publish(author: Path, relpath: str, text: str, branch: str = "main") -> None:
    target = author / relpath
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    _git(author, "add", relpath)
    _git(author, "commit", "--quiet", "-m", f"add {relpath}")
    _git(author, "push", "--quiet", "origin", f"HEAD:{branch}")


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    bare = tmp_path / "origin.git"
    subprocess.run(
        ["git", "init", "--quiet", "--bare", "--initial-branch=main", str(bare)], check=True
    )
    return bare


@pytest.fixture
def author(tmp_path: Path, origin: Path) -> Path:
    clone = _clone(origin, tmp_path / "author")
    _publish(clone, "README.md", "one\n")
    _publish(clone, "second.txt", "two\n")
    return clone


@pytest.fixture
def checkout(tmp_path: Path, origin: Path, author: Path) -> Path:
    return _clone(origin, tmp_path / "checkout")


def _sync(checkout: Path, runner=subprocess.run):
    return sr.sync_one("r", str(checkout), apply=True, runner=runner)


def test_an_untracked_file_rides_the_fast_forward_unchanged(author, checkout):
    (checkout / "uv.lock").write_bytes(STRAY)
    _publish(author, "incoming.txt", "new\n")

    plan, _ = _sync(checkout)

    assert plan.action == "ff"
    assert _git(checkout, "rev-parse", "HEAD") == _git(author, "rev-parse", "HEAD")
    assert (checkout / "incoming.txt").is_file()
    assert (checkout / "uv.lock").read_bytes() == STRAY


def test_an_untracked_file_rides_the_unshallow_fast_forward(tmp_path, origin, author):
    shallow = _clone(origin, tmp_path / "shallow", "--depth=1")
    (shallow / "uv.lock").write_bytes(STRAY)
    _publish(author, "incoming.txt", "new\n")

    plan, _ = _sync(shallow)

    assert plan.action == "unshallow_ff"
    assert _git(shallow, "rev-parse", "HEAD") == _git(author, "rev-parse", "HEAD")
    assert (shallow / "uv.lock").read_bytes() == STRAY


def test_an_incoming_collision_is_its_own_outcome_and_changes_nothing(author, checkout):
    (checkout / "uv.lock").write_bytes(STRAY)
    before = _git(checkout, "rev-parse", "HEAD")
    _publish(author, "uv.lock", "the committed lockfile\n")

    plan, note = _sync(checkout)

    assert plan.action == sr.ACTION_COLLISION
    assert "uv.lock" in note and "nothing changed" in note
    assert _git(checkout, "rev-parse", "HEAD") == before
    assert (checkout / "uv.lock").read_bytes() == STRAY


@pytest.mark.parametrize("tracked_before", [False, True])
def test_a_file_replacing_a_directory_that_holds_an_untracked_file(
    author, checkout, tracked_before
):
    if tracked_before:
        _publish(author, "notes/kept.txt", "tracked\n")
        _git(checkout, "pull", "--quiet", "--ff-only")
        _git(author, "rm", "--quiet", "notes/kept.txt")
    (checkout / "notes").mkdir(exist_ok=True)
    (checkout / "notes" / "mine").write_bytes(STRAY)
    before = _git(checkout, "rev-parse", "HEAD")
    _publish(author, "notes", "a file now\n")

    plan, note = _sync(checkout)

    assert plan.action == sr.ACTION_COLLISION and "untracked notes" in note
    assert _git(checkout, "rev-parse", "HEAD") == before
    assert (checkout / "notes" / "mine").read_bytes() == STRAY


def test_a_tracked_change_still_blocks_the_fast_forward(author, checkout):
    (checkout / "README.md").write_text("edited here\n", encoding="utf-8")
    before = _git(checkout, "rev-parse", "HEAD")
    _publish(author, "incoming.txt", "new\n")

    plan, note = _sync(checkout)

    assert plan.action == "skip" and "1 behind origin/main" in note
    assert _git(checkout, "rev-parse", "HEAD") == before


def _strand(author: Path, checkout: Path) -> None:
    """Put the checkout ahead of origin/main by a commit published on another branch."""
    (checkout / "local.txt").write_text("elsewhere\n", encoding="utf-8")
    _git(checkout, "add", "local.txt")
    _git(checkout, "commit", "--quiet", "-m", "published elsewhere")
    _git(checkout, "push", "--quiet", "origin", "HEAD:other")


@pytest.mark.parametrize("hide", [False, True])
def test_a_reset_is_never_issued_over_an_untracked_file(author, checkout, hide):
    """The second arm hides untracked files by config, which must not hide them from us."""
    if hide:
        _git(checkout, "config", "status.showUntrackedFiles", "no")
    _strand(author, checkout)
    (checkout / "uv.lock").write_bytes(STRAY)
    before = _git(checkout, "rev-parse", "HEAD")
    issued = []

    def runner(cmd, **kw):
        issued.append(cmd[3])
        assert cmd[3] != "reset", "a hard reset was issued over an untracked file"
        return subprocess.run(cmd, **kw)

    plan, note = _sync(checkout, runner)

    assert plan.action == "skip" and "1 untracked file(s)" in note
    assert "status" in issued
    assert _git(checkout, "rev-parse", "HEAD") == before


def test_a_status_that_failed_is_could_not_look_and_resets_nothing(author, checkout):
    """Unread, it is not a clean tree: here origin carries the file a reset would overwrite."""
    _strand(author, checkout)
    _publish(author, "stray", "theirs\n")
    (checkout / "stray").write_bytes(STRAY)
    _git(checkout, "config", "status.renames", "notabool")

    plan, note = _sync(checkout)

    assert plan.action == sr.ACTION_UNREADABLE and "git status failed" in note
    assert (checkout / "stray").read_bytes() == STRAY


def test_a_dry_run_plans_the_fast_forward_and_moves_nothing(author, checkout):
    before = _git(checkout, "rev-parse", "HEAD")
    _publish(author, "incoming.txt", "new\n")

    results = sr.sync_all(apply=False, checkouts=[("r", str(checkout), "")])

    assert [plan.action for plan, _ in results] == ["ff"]
    assert _git(checkout, "rev-parse", "HEAD") == before


def test_the_sweep_targets_the_declared_primary_branch(author, checkout):
    """Production runs ``release`` here; origin's default is ``main``."""
    _git(author, "push", "--quiet", "origin", "HEAD:release")
    _git(checkout, "fetch", "--quiet", "origin")
    _git(checkout, "checkout", "--quiet", "release")
    _publish(author, "incoming.txt", "new\n", branch="release")

    results = sr.sync_all(apply=True, checkouts=[("r", str(checkout), "release")])

    assert [plan.action for plan, _ in results] == ["ff"]
    assert _git(checkout, "rev-parse", "HEAD") == _git(author, "rev-parse", "HEAD")


def test_the_reset_repair_still_runs_when_nothing_is_untracked(author, checkout):
    _strand(author, checkout)
    assert _sync(checkout)[0].action == "reset"
    assert _git(checkout, "rev-parse", "HEAD") == _git(author, "rev-parse", "HEAD")
