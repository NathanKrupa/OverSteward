# ABOUTME: Picks and runs the gaudi that belongs to the checkout under review, and says which one it was.
# ABOUTME: When that gaudi cannot run there is no answer; another repo's is never put in its place.

"""Whose gaudi reads a reviewed checkout's files (OS#454, OS#552, OS#652).

The assembler runs under OverSteward's interpreter, but the files belong to the
reviewed repo, and so does the rule set they are held to. In order:

1. A checkout that *is* gaudi is read by its own source tree. Its `.venv/bin/gaudi`
   imports the primary checkout's `src/`, so in a worktree that binary measures
   the code the change replaces.
2. A checkout with a gaudi in its `.venv` is read by that one.
3. A checkout whose `pyproject.toml` names gaudi-linter but whose `.venv` has none
   gets no answer. Its gaudi is missing, and ours has another version's rules.
4. A checkout that uses no gaudi is read by the assembler's, and the section says so.

Every answer carries the version and path that produced it.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from oversteward.gaudi_binary import gaudi_binary

_VERSION = re.compile(r"^gaudi, version (\S+)$", re.MULTILINE)
_PACKAGE_NAME = "gaudi-linter"
_WHERE = "import gaudi; print(gaudi.__file__)"
_PACKS = "gaudi.packs"
_INSTALLED_PACKS = (
    "from importlib.metadata import entry_points; "
    f"print(*sorted({{f'{{e.name}}={{e.value}}' for e in entry_points(group='{_PACKS}')}}), sep='\\n')"
)


@dataclass(frozen=True)
class ReviewedGaudi:
    """One gaudi, run from the reviewed checkout's root."""

    root: Path
    argv: tuple[str, ...]
    path: str
    whose: str
    #: The source tree this gaudi must be imported from, when it is not installed.
    source: Path | None = None

    def _answer(self, *args: str) -> str | None:
        """Stdout of a run that exited 0, or None."""
        return _output([*self.argv, *args], self.root, self.source)

    @cached_property
    def version(self) -> str | None:
        """Which version this gaudi is, or None when it cannot run or cannot be named.

        A source tree's `--version` prints the version *installed* beside it, which
        need not be the tree's, so a tree is named by its own `pyproject.toml`.
        """
        said = self._answer("--version")
        if said is None:
            return None
        if self.source is not None:
            return _declared_version(self.root)
        found = _VERSION.search(said)
        return found.group(1) if found else None

    def report(self, relpaths: list[str]) -> str | None:
        """One `gaudi check --severity warn --format json` per file, merged.

        Per file because `gaudi check` takes a single positional path and exits
        0 while rejecting a second one on stderr — a multi-path invocation would
        return success having read nothing (`pr-workflow.md`: rc=0 is not a pass
        on its own).
        """
        if self.version is None:
            return None
        reports: dict[str, object] = {}
        for relpath in relpaths:
            out = self._answer(
                "check", "--severity", "warn", "--format", "json", "--no-exit-code", relpath
            )
            if out is None:
                return None
            try:
                reports[relpath] = json.loads(out)
            except json.JSONDecodeError:
                return None
        return json.dumps(reports, indent=2, sort_keys=True)

    def described(self, ours: ReviewedGaudi | None) -> str:
        """Which gaudi this is, and how its version compares with the assembler's."""
        if self.version is None:
            return f"The gaudi that belongs here could not run: {self.whose}, `{self.path}`."
        text = f"gaudi {self.version} at `{self.path}`: {self.whose}."
        if self.source is not None:
            text += " A `version` inside the report below is the installed package's, not this tree's."
        if ours is not None and ours.version not in (None, self.version):
            text += f" The assembler's own gaudi is {ours.version}, and was not used."
        return text


def _project(root: Path) -> dict:
    """The `[project]` table of ``root``'s `pyproject.toml`, empty when it cannot be read."""
    try:
        text = (root / "pyproject.toml").read_text(encoding="utf-8")
        project = tomllib.loads(text).get("project")
    except (OSError, ValueError):
        return {}
    return project if isinstance(project, dict) else {}


def _declared_version(root: Path) -> str | None:
    """The version ``root`` gives itself, or None when it gives none."""
    version = _project(root).get("version")
    return version if isinstance(version, str) else None


def _pack_mismatch(root: Path, python: str, source: Path) -> str:
    """How the packs a gaudi tree declares differ from those it would load, or ``""``.

    gaudi finds its rule packs through the *installed* package's entry points, so a
    pack the tree adds or renames is never loaded, and its report does not say so.
    """
    packs = _project(root).get("entry-points", {}).get(_PACKS, {})
    declared = sorted(f"{name}={value}" for name, value in packs.items())
    installed = _output([python, "-c", _INSTALLED_PACKS], root, source)
    if installed is None:
        return "its installed rule packs could not be listed"
    if installed.split() == declared:
        return ""
    return f"it declares the rule packs {declared}, but would load {installed.split()}"


def _output(args: list[str], root: Path, source: Path | None) -> str | None:
    """Stdout of a successful command that imports from ``source`` or from its own install.

    The caller's PYTHONPATH is dropped: one naming another gaudi tree would put
    that tree's rules behind this gaudi's name.
    """
    env = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
    if source is not None:
        env["PYTHONPATH"] = str(source)
    try:
        proc = subprocess.run(  # nosec B603 - fixed argv, no shell, no untrusted words
            args, cwd=str(root), env=env, capture_output=True, text=True, check=False
        )
    except OSError:
        return None
    return proc.stdout if proc.returncode == 0 else None


def _source_tree_gaudi(root: Path, python: str) -> ReviewedGaudi | str:
    """The gaudi in ``root``'s own `src/`, or why it is not the one that would run."""
    source = root / "src"
    own_python = root / ".venv" / "bin" / "python"
    if own_python.exists():
        python = str(own_python)
    imported = (_output([python, "-c", _WHERE], root, source) or "").strip()
    if not imported or not Path(imported).resolve().is_relative_to(source.resolve()):
        return (
            "This checkout is gaudi, and its own source tree could not be run: "
            f"`{python}` imports {imported or 'no gaudi'}. No other gaudi was used."
        )
    mismatch = _pack_mismatch(root, python, source)
    if mismatch:
        return (
            f"This checkout is gaudi, and {mismatch}. Install it into a venv of its own "
            "to read these files. No other gaudi was used."
        )
    return ReviewedGaudi(
        root=root,
        argv=(python, "-m", "gaudi.cli"),
        path=imported,
        whose="the reviewed checkout's own source tree",
        source=source,
    )


def _names_gaudi(root: Path) -> bool:
    """True when the checkout depends on gaudi. An unreadable file counts as naming it."""
    try:
        return _PACKAGE_NAME in (root / "pyproject.toml").read_text(encoding="utf-8")
    except FileNotFoundError:
        return False
    except (OSError, UnicodeDecodeError):
        return True


def assemblers_gaudi(root: Path, python: str = sys.executable) -> ReviewedGaudi | None:
    """The gaudi beside ``python``, the assembler's own interpreter, pointed at ``root``."""
    binary = gaudi_binary(python)
    if binary is None:
        return None
    return ReviewedGaudi(
        root, (str(binary),), str(binary), "the assembler's own, since this repo names no gaudi"
    )


def reviewed_gaudi(root: Path, python: str = sys.executable) -> ReviewedGaudi | str:
    """The gaudi that reads ``root``'s files, or the reason there is none."""
    if (root / "src" / "gaudi" / "cli.py").is_file():
        return _source_tree_gaudi(root, python)
    pinned = gaudi_binary(str(root / ".venv" / "bin" / "python"))
    if pinned is not None:
        return ReviewedGaudi(root, (str(pinned),), str(pinned), "the reviewed checkout's own")
    if _names_gaudi(root):
        return (
            f"This checkout's `pyproject.toml` names {_PACKAGE_NAME}, but its `.venv` has no "
            "gaudi. No other gaudi was used."
        )
    return assemblers_gaudi(root, python) or "This repo names no gaudi, and the assembler has none either."
