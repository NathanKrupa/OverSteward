# ABOUTME: The bootstrap CLAUDE.md documents keeps the /pipeline-status database driver (OS#275).
# ABOUTME: Reads the documented command, pyproject.toml and uv.lock; installs nothing and never touches the shared venv.

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _documented_extras() -> set[str]:
    """The extras of the `uv sync` command CLAUDE.md gives for a fresh checkout."""
    text = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    (command,) = re.findall(r"Bootstrap a fresh checkout with `(uv sync[^`]*)`", text)
    return set(re.findall(r"--extra (\S+)", command))


def _locked(extra: str) -> set[str]:
    """The packages ``uv.lock`` gives one extra: what an exact sync of it keeps."""
    lock = tomllib.loads((REPO_ROOT / "uv.lock").read_text(encoding="utf-8"))
    (project,) = [p for p in lock["package"] if p["name"] == "oversteward"]
    return {dependency["name"] for dependency in project["optional-dependencies"][extra]}


def _declared(extra: str) -> set[str]:
    """The packages ``pyproject.toml`` gives one extra, following an extra it includes."""
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    names: set[str] = set()
    for requirement in project["optional-dependencies"][extra]:
        included = re.fullmatch(r"oversteward\[(\w+)\]", requirement)
        names |= _declared(included[1]) if included else {re.match(r"[\w-]+", requirement)[0]}
    return names


@pytest.mark.parametrize("packages_of", [_declared, _locked], ids=["pyproject", "lock"])
def test_the_documented_bootstrap_keeps_the_pipeline_status_driver(packages_of) -> None:
    kept = set().union(*(packages_of(extra) for extra in _documented_extras()))
    assert "psycopg" in kept
