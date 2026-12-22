# ABOUTME: A linked worktree's empty data/dream never rebuilds the review surface or takes a ledger row (OS#703).
# ABOUTME: Runs the real CLI from a copied tree whose .git is a file or a directory; every store is a temp one.

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HOLDS = "# Memory Review Queue\n\n## a hold only the primary checkout knows\n"
STATE = ("processed_transcripts.jsonl", "flagged.jsonl", "corrections.jsonl")


@pytest.fixture(scope="module")
def code(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The package and the CLI on their own: defaults come from where the module file sits."""
    root = tmp_path_factory.mktemp("code")
    ignore = shutil.ignore_patterns("__pycache__")
    shutil.copytree(REPO_ROOT / "src" / "oversteward", root / "src" / "oversteward", ignore=ignore)
    (root / "scripts").mkdir()
    shutil.copy(REPO_ROOT / "scripts" / "dream.py", root / "scripts" / "dream.py")
    return root


class Tree:
    """One checkout of the code, and a fixture store beside it."""

    def __init__(self, code: Path, tmp_path: Path, *, linked: bool) -> None:
        self.root, self.tmp = tmp_path / "checkout", tmp_path
        shutil.copytree(code, self.root)
        if linked:
            (self.root / ".git").write_text("gitdir: /elsewhere/.git/worktrees/x\n", encoding="utf-8")
        else:
            (self.root / ".git").mkdir()
        self.repo = tmp_path / "store-repo"
        self.store = self.repo / "memory"
        self.store.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.review = self.store / "MEMORY_REVIEW.md"
        self.review.write_text(HOLDS, encoding="utf-8")
        self.runs = tmp_path / "runs.jsonl"

    def write(self, name: str, payload: object) -> str:
        path = self.tmp / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        return str(path)

    def argv(self, command: str) -> list[str]:
        """``command`` with every path named but the ones under test."""
        store = ["--store", str(self.store), "--store-repo", str(self.repo)]
        if command == "drain":
            return ["cycle", "drain", *store, "--no-commit"]
        if command == "finalize":
            results = self.write("results.json", {"transcripts": []})
            queue = str(self.tmp / "queue.jsonl")
            return ["cycle", "finalize", "--results", results, *store, "--queue", queue]
        if command == "aborted":
            return ["correction", "apply", "--aborted", "test", *store]
        sheet = self.write("sheet.json", {"worklist": []})
        return ["correction", "apply", "--worksheet", sheet, "--verdicts", self.write("v.json", []), *store]

    def run(self, command: str, *named: str) -> subprocess.CompletedProcess[str]:
        lock = ["--lock", str(self.tmp / "lock"), "--runs", str(self.runs)]
        env = {
            **os.environ,
            "PYTHONPATH": str(self.root / "src"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
        }
        script = str(self.root / "scripts" / "dream.py")
        return subprocess.run(
            [sys.executable, script, *self.argv(command), *lock, *named],
            capture_output=True, text=True, env=env, cwd=self.tmp, check=False,
        )

    def state(self, name: str) -> str:
        """The live state file of this name, somewhere that is not this checkout."""
        return str(self.tmp / "primary" / name)


#: Each command, and the options it may not leave to default in a linked worktree.
NEEDS = {
    "drain": {"--flagged": "flagged.jsonl"},
    "finalize": {"--ledger": "processed_transcripts.jsonl"},
    "apply": {"--flagged": "flagged.jsonl", "--corrections-ledger": "corrections.jsonl"},
    "aborted": {"--corrections-ledger": "corrections.jsonl"},
}
UNNAMED = [(command, option) for command, options in NEEDS.items() for option in options]


@pytest.mark.parametrize(("command", "left_out"), UNNAMED)
def test_a_linked_worktree_writes_nothing_while_a_state_path_is_unnamed(
    code: Path, tmp_path: Path, command: str, left_out: str
) -> None:
    tree = Tree(code, tmp_path, linked=True)
    named = [part for o, name in NEEDS[command].items() if o != left_out for part in (o, tree.state(name))]
    done = tree.run(command, *named)

    assert tree.review.read_text(encoding="utf-8") == HOLDS
    assert done.returncode == 2, done.stderr
    assert "is a linked worktree" in done.stderr and f"name {left_out} " in done.stderr
    assert "Traceback" not in done.stderr
    assert done.stdout == ""
    assert not tree.runs.exists(), "refused only after the run lock was taken"
    assert not (tree.root / "data").exists()


HOLD = {
    "candidate": {"type": "feedback", "description": "a live hold", "body": "b", "provenance": "claude-inferred",
                  "confidence": "high", "is_procedural": True},
    "reason": "test", "similarity": 0.9, "nearest_filename": "",
}


@pytest.mark.parametrize("linked", [True, False], ids=["linked", "primary"])
@pytest.mark.parametrize("blank", ["", " "], ids=["empty", "space"])
@pytest.mark.parametrize(("command", "option"), [*UNNAMED, ("finalize", "--flagged")])
def test_an_empty_state_path_is_refused_and_never_means_the_default(
    code: Path, tmp_path: Path, command: str, option: str, blank: str, linked: bool
) -> None:
    """An unset shell variable is not a path: the default it would fall back to is the live open set."""
    tree = Tree(code, tmp_path, linked=linked)
    live = tree.root / "data" / "dream" / "flagged.jsonl"
    live.parent.mkdir(parents=True)
    live.write_text(json.dumps(HOLD) + "\n", encoding="utf-8")
    before = live.read_bytes()
    others = [part for o, name in NEEDS[command].items() if o != option for part in (o, tree.state(name))]
    done = tree.run(command, *others, option, blank)

    assert live.read_bytes() == before, "the open set was drained"
    assert tree.review.read_text(encoding="utf-8") == HOLDS
    assert done.returncode == 2, done.stderr
    assert f"argument {option}: " in done.stderr and "empty" in done.stderr
    assert "Traceback" not in done.stderr
    assert not tree.runs.exists()
    assert [path.name for path in live.parent.iterdir()] == ["flagged.jsonl"]


@pytest.mark.parametrize("command", NEEDS)
def test_a_linked_worktree_runs_once_its_state_paths_are_named(
    code: Path, tmp_path: Path, command: str
) -> None:
    tree = Tree(code, tmp_path, linked=True)
    done = tree.run(command, *(part for o, name in NEEDS[command].items() for part in (o, tree.state(name))))

    assert done.returncode == 0, done.stderr
    assert not (tree.root / "data").exists(), "state was written into the worktree"


@pytest.mark.parametrize("command", NEEDS)
def test_the_primary_checkout_needs_no_path_named(code: Path, tmp_path: Path, command: str) -> None:
    tree = Tree(code, tmp_path, linked=False)
    done = tree.run(command)

    assert done.returncode == 0, done.stderr
    kept = tree.root / "data" / "dream"
    if command in ("apply", "aborted"):
        assert (kept / "corrections.jsonl").is_file()
    written = {path.name for path in kept.glob("*")} if kept.is_dir() else set()
    assert written <= set(STATE)
