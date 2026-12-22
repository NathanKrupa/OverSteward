# ABOUTME: A re-review's diff over real back-merges — the base's payload out, the author's work in.
# ABOUTME: Clean, conflicted, repeated and dropped merges, each built with git in a throwaway repo.

"""OS#470: `--since` handed the reviewer everything a back-merge brought with it.

The merge base of the reviewed commit and HEAD is the reviewed commit itself,
so no merge-base formula removes the payload. These repos hold the shapes that
tell the candidates apart: a conflict resolved inside the merge commit is lost
by a first-parent walk that skips merges, and a trunk file the author dropped
while merging is lost by any diff limited to the author's own paths.
"""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest

from oversteward.review_collector import ShellCollector


class _Repo:
    def __init__(self, root):
        self.root = root
        root.mkdir()
        self.git("init", "-q", "-b", "master")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "T")
        self.commit("base", {"shared.py": "VALUE = 1\n", "trunk.py": "T = 1\n"})
        self.git("checkout", "-qb", "feature")
        self.reviewed = self.commit("work", {"shared.py": "VALUE = 2\n", "mine.py": "M = 1\n"})

    def git(self, *args, check=True) -> str:
        done = subprocess.run(
            ["git", "-C", str(self.root), *args], check=check, capture_output=True, text=True
        )
        return done.stdout.strip()

    def commit(self, message, files) -> str:
        for name, text in files.items():
            (self.root / name).write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def on_master(self, message, files) -> None:
        self.git("checkout", "-q", "master")
        self.commit(message, files)
        self.git("checkout", "-q", "feature")

    def back_merge(self, resolution=None) -> None:
        self.git("merge", "-q", "--no-edit", "master", check=resolution is None)
        if resolution is not None:
            assert self.git("ls-files", "--unmerged"), "the fixture must really conflict"
            self.commit("merge master", resolution)
        assert len(self.git("rev-list", "--parents", "-1", "HEAD").split()) == 3

    def delta(self) -> str | None:
        return ShellCollector(self.root).delta(self.reviewed, "master")


@pytest.fixture
def repo(tmp_path):
    return _Repo(tmp_path / "repo")


def test_without_a_back_merge_the_delta_is_the_plain_diff(repo):
    repo.commit("fix", {"mine.py": "M = 2\n"})
    assert repo.delta() == repo.git("diff", "--no-color", repo.reviewed, "HEAD") + "\n"


def test_a_clean_back_merge_leaves_only_what_the_author_wrote(repo):
    repo.commit("fix before", {"mine.py": "M = 2\n"})
    repo.on_master("someone else's work", {"trunk.py": "T = 2\n", "payload.py": "P = 1\n"})
    repo.back_merge()
    repo.commit("fix after", {"later.py": "L = 1\n"})
    # The premise: the raw diff really does carry the payload.
    assert "payload.py" in repo.git("diff", repo.reviewed, "HEAD")

    delta = repo.delta()

    assert "+M = 2" in delta and "+L = 1" in delta
    assert "payload.py" not in delta and "trunk.py" not in delta
    assert "conflicts with the reviewed work" not in delta


def test_the_authors_edit_to_a_file_the_back_merge_brought_is_kept(repo):
    repo.on_master("someone else's work", {"payload.py": "P = 1\n"})
    repo.back_merge()
    repo.commit("edit theirs", {"payload.py": "P = 2\n"})

    delta = repo.delta()

    assert "-P = 1" in delta and "+P = 2" in delta


def test_a_conflict_resolved_in_the_merge_commit_is_shown(repo):
    repo.on_master("rival edit", {"shared.py": "VALUE = 3\n", "payload.py": "P = 1\n"})
    repo.back_merge(resolution={"shared.py": "VALUE = 99\n"})

    delta = repo.delta()

    assert "+VALUE = 99" in delta
    assert "-VALUE = 2" in delta and "-VALUE = 3" in delta, "both sides of the conflict"
    assert "conflicts with the reviewed work" in delta and "CONFLICT (content)" in delta
    assert "payload.py" not in delta


def test_the_reviewers_git_config_does_not_change_the_document(repo):
    repo.git("config", "merge.conflictStyle", "diff3")
    repo.on_master("rival edit", {"shared.py": "VALUE = 3\n"})
    repo.back_merge(resolution={"shared.py": "VALUE = 99\n"})

    assert "-<<<<<<<" in repo.delta() and "|||||||" not in repo.delta()


def test_a_conflict_resolved_to_the_reviewed_side_is_still_named(repo):
    """The author kept a file master deleted: no bytes changed, and a decision was made."""
    repo.git("checkout", "-q", "master")
    repo.git("rm", "-q", "shared.py")
    repo.git("commit", "-qm", "drop it")
    repo.git("checkout", "-q", "feature")
    repo.back_merge(resolution={"shared.py": "VALUE = 2\n"})

    delta = repo.delta()

    assert "CONFLICT (modify/delete)" in delta and "shared.py" in delta


def test_a_trunk_change_dropped_while_merging_is_shown(repo):
    repo.on_master("a guard", {"trunk.py": "T = 1\nGUARD = True\n"})
    repo.git("merge", "-q", "--no-commit", "--no-ff", "master")
    repo.commit("merge master", {"trunk.py": "T = 1\n"})

    assert "-GUARD = True" in repo.delta()


def test_two_back_merges_both_drop_out(repo):
    repo.on_master("one", {"payload.py": "P = 1\n"})
    repo.back_merge()
    repo.commit("fix", {"mine.py": "M = 2\n"})
    repo.on_master("two", {"payload.py": "P = 2\n", "more.py": "Q = 1\n"})
    repo.back_merge()

    delta = repo.delta()

    assert "+M = 2" in delta
    assert "payload.py" not in delta and "more.py" not in delta


def test_a_merge_of_some_other_branch_is_not_the_bases_payload(repo):
    repo.git("checkout", "-q", "-b", "other", "master")
    repo.commit("unreviewed", {"unreviewed.py": "U = 1\n"})
    repo.git("checkout", "-q", "feature")
    repo.git("merge", "-q", "--no-edit", "other")

    assert "+U = 1" in repo.delta()


def test_a_back_merge_alone_is_an_empty_delta(repo):
    repo.on_master("someone else's work", {"payload.py": "P = 1\n"})
    repo.back_merge()
    assert repo.delta() == ""


@pytest.mark.parametrize(("since", "base"), [("no-such-commit", "master"), ("HEAD", "no-such-ref")])
def test_a_ref_git_cannot_read_is_could_not_look_and_not_an_empty_delta(repo, since, base):
    assert ShellCollector(repo.root).delta(since, base) is None


def test_a_merge_git_gave_up_on_is_could_not_look_even_if_it_named_a_tree(
    repo, tmp_path, monkeypatch
):
    """Only exit 0 and 1 are answers; a tree printed before a failure is not one."""
    real = shutil.which("git")
    stub = tmp_path / "bin" / "git"
    stub.parent.mkdir()
    stub.write_text(
        f'#!/bin/sh\ncase " $* " in *" merge-tree "*) {real} rev-parse "HEAD^{{tree}}"; exit 2;; '
        f'esac\nexec {real} "$@"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stub.parent}{os.pathsep}{os.environ['PATH']}")

    assert repo.delta() is None
