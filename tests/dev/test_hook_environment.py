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


def _as_a_hook(root: Path, basetemp: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run pytest with the location variables a hook in ``root`` can export."""
    inherited = {
        "GIT_DIR": str(root / ".git"),
        "GIT_WORK_TREE": str(root),
        "GIT_INDEX_FILE": str(root / ".git/index"),
    }
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        + [f"--basetemp={basetemp}", *args],
        cwd=TESTS.parent,
        capture_output=True,
        text=True,
        env={**os.environ, **inherited},
    )


@pytest.mark.parametrize("module", ["test_new_session.py", "test_require_formatted_commit.py"])
def test_a_hooks_repository_is_untouched_by_the_scratch_repos(hooks_repo, tmp_path, module) -> None:
    before = _state(hooks_repo)
    done = _as_a_hook(hooks_repo, tmp_path / "child", str(TESTS / "dev" / module))
    assert done.returncode == 0, done.stdout[-3000:]
    assert " passed" in done.stdout
    assert _state(hooks_repo) == before


def test_the_variables_are_gone_before_a_module_is_collected(hooks_repo, tmp_path) -> None:
    """``test_gate_prescriptions.py`` draws one case per file git lists, as it is collected.

    Pointed at the hook's repository it finds none, and those tests are not run at all.
    """
    done = _as_a_hook(
        hooks_repo, tmp_path / "child", "--collect-only", str(TESTS / "test_gate_prescriptions.py")
    )
    assert done.returncode == 0, done.stdout[-3000:]
    assert "[shared/agents/adversarial-reviewer.md]" in done.stdout
