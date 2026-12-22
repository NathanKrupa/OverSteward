# ABOUTME: The suite run as a git hook would run it never touches the hook's own repository (OS#363).
# ABOUTME: A throwaway repository stands in for the hook's; every inherited GIT_* variable names it.

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parents[1]


@pytest.fixture
def hooks_repo(tmp_path: Path) -> Path:
    """The repository a hook would be running in, with one commit and a clean index."""
    root = tmp_path / "hooks-repo"
    root.mkdir()

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "T")
    (root / "kept.txt").write_text("kept\n", encoding="utf-8")
    git("add", "kept.txt")
    git("commit", "-qm", "base")
    return root


def _state(root: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _locations(root: Path) -> dict[str, str]:
    gitdir = root / ".git"
    return {
        "GIT_DIR": str(gitdir),
        "GIT_WORK_TREE": str(root),
        "GIT_INDEX_FILE": str(gitdir / "index"),
        "GIT_COMMON_DIR": str(gitdir),
        "GIT_OBJECT_DIRECTORY": str(gitdir / "objects"),
        "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(gitdir / "objects"),
    }


def _as_a_hook(root: Path, basetemp: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run pytest with every variable that can point git at ``root``."""
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        + [f"--basetemp={basetemp}", *args],
        cwd=TESTS.parent,
        capture_output=True,
        text=True,
        env={**os.environ, **_locations(root)},
    )


@pytest.mark.parametrize("module", ["test_new_session.py", "test_require_formatted_commit.py"])
def test_a_hooks_repository_is_untouched_by_the_scratch_repos(hooks_repo, tmp_path, module) -> None:
    before = _state(hooks_repo)
    done = _as_a_hook(hooks_repo, tmp_path / "child", str(TESTS / "dev" / module))
    assert done.returncode == 0, done.stdout[-3000:]
    assert " passed" in done.stdout
    assert _state(hooks_repo) == before


def test_the_conftest_leaves_no_git_variable_of_any_name(hooks_repo) -> None:
    code = (
        "import os, runpy, sys; runpy.run_path(sys.argv[1]); "
        "print(sorted(name for name in os.environ if name.startswith('GIT_')))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(TESTS / "conftest.py")],
        capture_output=True,
        text=True,
        env={**os.environ, **_locations(hooks_repo), "GIT_PREFIX": "tests/"},
    )
    assert (done.stdout, done.stderr) == ("[]\n", "")


def test_the_variables_are_gone_before_a_module_is_collected(hooks_repo, tmp_path) -> None:
    """``test_gate_prescriptions.py`` draws one case per file git lists, as it is collected.

    Pointed at the hook's repository it finds none, and those tests are not run at all.
    """
    done = _as_a_hook(
        hooks_repo, tmp_path / "child", "--collect-only", str(TESTS / "test_gate_prescriptions.py")
    )
    assert done.returncode == 0, done.stdout[-3000:]
    assert "[shared/agents/adversarial-reviewer.md]" in done.stdout
