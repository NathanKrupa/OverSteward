# ABOUTME: Two things sync_repos must not do quietly: call an unfetched checkout current (OS#929),
# ABOUTME: and overwrite an ignored file, which git treats as expendable, when it moves a branch.

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from tests.dev.test_sync_repos import _R, _state, sr
from tests.dev.test_sync_repos_untracked import (  # noqa: F401 — the fixtures are used by name
    STRAY,
    _clone,
    _git,
    _publish,
    _strand,
    _sync,
    author,
    checkout,
    origin,
)

# --- a fetch that failed ----------------------------------------------------


def _failing(verb: str, failure):
    """Run git for real, except that ``git <verb>`` answers with ``failure``."""

    def runner(cmd, **kw):
        if cmd[3] != verb:
            return subprocess.run(cmd, **kw)
        if isinstance(failure, Exception):
            raise failure
        return failure

    return runner


def test_a_checkout_whose_remote_is_gone_is_not_current(author, checkout, origin):
    """The remote moved on, then vanished: the old remote ref says 0 behind."""
    before = _git(checkout, "rev-parse", "HEAD")
    _publish(author, "incoming.txt", "new\n")
    origin.rename(origin.with_name("gone.git"))

    plan, note = _sync(checkout)

    assert plan.action == sr.ACTION_UNFETCHED
    assert "origin/main" in note and "does not appear to be a git repository" in note
    assert _git(checkout, "rev-parse", "HEAD") == before
    assert sr.exit_code_for([plan]) == sr.EXIT_COULD_NOT_LOOK == 2


@pytest.mark.parametrize(
    "failure, words",
    [
        (_R(returncode=128, stderr="fatal: Could not resolve host\nmore\n"), "Could not resolve"),
        (_R(returncode=1), "no reason given"),
        (subprocess.TimeoutExpired(["git"], 300), "timed out"),
    ],
)
def test_a_failed_fetch_is_named_with_its_reason(checkout, failure, words):
    plan, note = _sync(checkout, _failing("fetch", failure))
    assert plan.action == sr.ACTION_UNFETCHED and words in note


@pytest.mark.parametrize(
    "state",
    [
        dict(),
        dict(behind=7),
        dict(shallow=True),
        dict(ahead=2, unpushed=0),
        dict(ahead=2, unpushed=2),
        dict(dirty=1),
        dict(current_branch="feat/x"),
    ],
)
def test_nothing_is_decided_from_an_unfetched_remote(state):
    """Each of these is a measured answer or an action when the fetch worked."""
    plan = sr.plan_sync(_state(fetch_error="fatal: no route", **state))
    assert plan.action == sr.ACTION_UNFETCHED
    assert sr.plan_sync(_state(**state)).action != sr.ACTION_UNFETCHED


# --- an ignored file in the way ---------------------------------------------


def _ignore(author: Path, checkout: Path, pattern: str) -> None:
    _publish(author, ".gitignore", f"{pattern}\n")
    _git(checkout, "fetch", "--quiet", "origin")
    _git(checkout, "merge", "--quiet", "--ff-only", "origin/main")


def _publish_ignored(author: Path, relpath: str, branch: str = "main") -> None:
    target = author / relpath
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("theirs\n", encoding="utf-8")
    _git(author, "add", "--force", relpath)
    _git(author, "commit", "--quiet", "-m", f"add {relpath}")
    _git(author, "push", "--quiet", "origin", f"HEAD:{branch}")


@pytest.mark.parametrize(
    "local, incoming",
    [
        ("notes.local", "notes.local"),
        ("caf\u00e9 notes.local", "caf\u00e9 notes.local"),
        # A file replacing the directory that holds the ignored one, and the reverse.
        ("cache.local/deep/mine", "cache.local"),
        ("cache.local", "cache.local/deep/theirs"),
    ],
)
def test_an_ignored_file_in_the_way_stops_the_fast_forward(author, checkout, local, incoming):
    _ignore(author, checkout, "*.local")
    mine = checkout / local
    mine.parent.mkdir(parents=True, exist_ok=True)
    mine.write_bytes(STRAY)
    before = _git(checkout, "rev-parse", "HEAD")
    _publish_ignored(author, incoming)

    plan, note = _sync(checkout)

    assert plan.action == sr.ACTION_COLLISION
    assert f"ignored {local} " in note and "nothing changed" in note
    assert mine.read_bytes() == STRAY
    assert _git(checkout, "rev-parse", "HEAD") == before
    assert sr.exit_code_for([plan]) == sr.EXIT_REFUSED


def test_an_ignored_file_in_the_way_stops_the_fast_forward_after_an_unshallow(
    tmp_path, author, origin
):
    _publish(author, ".gitignore", "*.local\n")
    shallow = _clone(origin, tmp_path / "shallow", "--depth=1")
    (shallow / "notes.local").write_bytes(STRAY)
    before = _git(shallow, "rev-parse", "HEAD")
    _publish_ignored(author, "notes.local")

    plan, note = _sync(shallow)

    assert plan.action == sr.ACTION_COLLISION and "ignored notes.local " in note
    assert (shallow / "notes.local").read_bytes() == STRAY
    assert _git(shallow, "rev-parse", "HEAD") == before


def test_an_ignored_nested_repository_in_the_way_stops_the_fast_forward(author, checkout):
    """Git lists it as ``vendor.local/`` and never names the files inside."""
    _ignore(author, checkout, "*.local")
    nested = checkout / "vendor.local"
    subprocess.run(["git", "init", "--quiet", str(nested)], check=True)
    (nested / "mine").write_bytes(STRAY)
    _publish_ignored(author, "vendor.local")

    plan, note = _sync(checkout)

    assert plan.action == sr.ACTION_COLLISION and "ignored vendor.local " in note
    assert (nested / "mine").read_bytes() == STRAY


def test_a_file_name_that_is_not_utf8_is_still_compared(author, checkout):
    _ignore(author, checkout, "*.local")
    name = os.fsdecode(b"caf\xe9.local")
    (checkout / name).write_bytes(STRAY)
    _publish_ignored(author, name)

    plan, note = _sync(checkout)

    assert plan.action == sr.ACTION_COLLISION and r"caf\xe9.local" in note
    assert (checkout / name).read_bytes() == STRAY


def test_an_ignored_file_in_the_way_stops_the_reset_repair(author, checkout):
    _ignore(author, checkout, "*.local")
    _strand(author, checkout)
    (checkout / "notes.local").write_bytes(STRAY)
    before = _git(checkout, "rev-parse", "HEAD")
    _publish_ignored(author, "notes.local")

    plan, note = _sync(checkout)

    assert plan.action == sr.ACTION_COLLISION and "ignored notes.local " in note
    assert (checkout / "notes.local").read_bytes() == STRAY
    assert _git(checkout, "rev-parse", "HEAD") == before


@pytest.mark.parametrize("strand", [False, True])
def test_an_ignored_file_no_incoming_commit_touches_blocks_nothing(author, checkout, strand):
    """Its neighbours arrive: a sibling, a name it prefixes, and a file in its directory."""
    _ignore(author, checkout, "*.local")
    if strand:
        _strand(author, checkout)
    (checkout / "cache").mkdir()
    for name in ("notes.local", "cache/mine.local"):
        (checkout / name).write_bytes(STRAY)
    for name in ("other.local", "notes.local.txt", "cache/theirs.txt"):
        _publish_ignored(author, name)

    plan, _ = _sync(checkout)

    assert plan.action == ("reset" if strand else "ff")
    assert _git(checkout, "rev-parse", "HEAD") == _git(author, "rev-parse", "HEAD")
    assert (checkout / "notes.local").read_bytes() == STRAY
    assert (checkout / "cache/mine.local").read_bytes() == STRAY


def test_a_tracked_file_an_ignore_rule_matches_is_still_updated(author, checkout):
    """Tracked wins over ignored, so a change to it is not a collision."""
    _publish_ignored(author, "notes.local")
    _ignore(author, checkout, "*.local")
    (author / "notes.local").write_text("changed\n", encoding="utf-8")
    _git(author, "commit", "--quiet", "-am", "change it")
    _git(author, "push", "--quiet", "origin", "HEAD:main")

    assert _sync(checkout)[0].action == "ff"
    assert (checkout / "notes.local").read_text(encoding="utf-8") == "changed\n"


@pytest.mark.parametrize("verb", ["diff-tree", "ls-files"])
@pytest.mark.parametrize("strand", [False, True])
def test_a_collision_check_that_could_not_read_changes_nothing(author, checkout, verb, strand):
    _ignore(author, checkout, "*.local")
    if strand:
        _strand(author, checkout)
    (checkout / "notes.local").write_bytes(STRAY)
    before = _git(checkout, "rev-parse", "HEAD")
    _publish_ignored(author, "notes.local")

    plan, note = _sync(checkout, _failing(verb, _R(returncode=128, stderr="fatal: broken\n")))

    assert plan.action == sr.ACTION_UNREADABLE and "fatal: broken" in note
    assert (checkout / "notes.local").read_bytes() == STRAY
    assert _git(checkout, "rev-parse", "HEAD") == before
    assert sr.exit_code_for([plan]) == sr.EXIT_COULD_NOT_LOOK


def test_a_long_list_of_ignored_files_is_cut_and_counted(author, checkout):
    _ignore(author, checkout, "*.local")
    (checkout / "cache.local").mkdir()
    for number in range(8):
        (checkout / "cache.local" / f"f{number}").write_bytes(STRAY)
    _publish_ignored(author, "cache.local")

    _, note = _sync(checkout)

    assert "cache.local/f4 and 3 more" in note and "f5" not in note


@pytest.mark.parametrize("linked", [False, True])
def test_a_nested_repository_that_is_not_ignored_is_not_written_into(author, checkout, linked):
    """Git lists only ``nested/``, so the ignored file inside is never named."""
    _ignore(author, checkout, "*.local")
    nested = checkout / "nested"
    if linked:
        _git(checkout, "worktree", "add", "--quiet", "--detach", str(nested))
    else:
        subprocess.run(["git", "init", "--quiet", str(nested)], check=True)
    (nested / "mine.local").write_bytes(STRAY)
    _publish_ignored(author, "nested/mine.local")

    plan, note = _sync(checkout)

    assert plan.action == sr.ACTION_COLLISION and "nested repository nested " in note
    assert (nested / "mine.local").read_bytes() == STRAY


def test_a_nested_repository_no_incoming_path_enters_blocks_nothing(author, checkout):
    subprocess.run(["git", "init", "--quiet", str(checkout / "nested")], check=True)
    (checkout / "stray.txt").write_bytes(STRAY)
    _publish(author, "incoming.txt", "new\n")

    assert _sync(checkout)[0].action == "ff"


# --- a local read that failed ------------------------------------------------


@pytest.mark.parametrize("failure", [_R(returncode=128), subprocess.TimeoutExpired(["git"], 300)])
@pytest.mark.parametrize(
    "words",
    ["--is-shallow-repository", "--abbrev-ref", "status", "--left-right"],
)
def test_a_local_read_that_failed_is_could_not_look(author, checkout, words, failure):
    """Unread, each of these left a default that planned a skip, a move or ``current``."""
    before = _git(checkout, "rev-parse", "HEAD")
    _publish(author, "incoming.txt", "new\n")

    def runner(cmd, **kw):
        if words not in cmd:
            return subprocess.run(cmd, **kw)
        if isinstance(failure, Exception):
            raise failure
        return failure

    plan, note = _sync(checkout, runner)

    assert plan.action == sr.ACTION_UNREADABLE and words in note and "failed" in note
    assert _git(checkout, "rev-parse", "HEAD") == before


def test_an_unshallow_that_failed_moves_nothing_and_says_so(tmp_path, author, origin):
    shallow = _clone(origin, tmp_path / "shallow", "--depth=1")
    before = _git(shallow, "rev-parse", "HEAD")
    _publish(author, "incoming.txt", "new\n")

    def runner(cmd, **kw):
        if "--unshallow" in cmd:
            return _R(returncode=128, stderr="fatal: the remote hung up\n")
        return subprocess.run(cmd, **kw)

    plan, note = _sync(shallow, runner)

    assert plan.action == sr.ACTION_FAILED and "unshallow failed: fatal: the remote" in note
    assert _git(shallow, "rev-parse", "HEAD") == before
