# ABOUTME: Proves bare pytest and gaudi, run with this repo's own config, never reach local scratch.
# ABOUTME: reports/ and scratchpad/ hold untracked one-off scripts that must never be imported or linted.

"""Local scratch stays out of the gates.

`reports/` and `scratchpad/` are local working space. What is tracked there is
prose and data; the Python is untracked one-off operational scripts, some of which act on a live system at import time.
A bare `pytest` from the primary checkout recursed into them because no
`testpaths` was set, so any file there named like a test was imported. gaudi
walked them too, so a clean tracked tree reported errors that belonged to no
commit.

Each test copies the repo's real config into a temporary tree, plants a decoy in
scratch beside a legitimate test, and runs the real tool. The decoys prove they
can fire: the pytest decoy writes a sentinel on import, and the gaudi decoy is
also planted outside scratch, where it must be reported.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from oversteward.gaudi_binary import gaudi_binary

REPO = Path(__file__).resolve().parent.parent
SCRATCH_DIRS = ("reports", "scratchpad")

#: A module-level ``verify=False`` request: an error-tier gaudi finding.
GAUDI_DECOY = 'import requests\n\nrequests.get("https://example.invalid", verify=False, timeout=5)\n'


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def pytest_tree(tmp_path: Path) -> Path:
    shutil.copy(REPO / "pyproject.toml", tmp_path / "pyproject.toml")
    _write(tmp_path / "tests" / "test_kept.py", "def test_kept():\n    pass\n")
    _write(tmp_path / "shared" / "scripts" / "dev" / "test_family.py", "def test_family():\n    pass\n")
    for name in SCRATCH_DIRS:
        sentinel = tmp_path / f"{name}-imported"
        _write(
            tmp_path / name / "probe" / f"{name}_decoy_test.py",
            f"from pathlib import Path\nPath({str(sentinel)!r}).write_text('x')\n\ndef test_decoy():\n    pass\n",
        )
    return tmp_path


def _collect(tree: Path) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
        cwd=tree,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_bare_pytest_never_imports_scratch(pytest_tree: Path) -> None:
    out = _collect(pytest_tree)
    assert "_decoy_test.py" not in out
    for name in SCRATCH_DIRS:
        assert not (pytest_tree / f"{name}-imported").exists(), f"pytest imported a module under {name}/"


def test_bare_pytest_still_collects_both_test_roots(pytest_tree: Path) -> None:
    out = _collect(pytest_tree)
    assert "tests/test_kept.py::test_kept" in out
    assert "shared/scripts/dev/test_family.py::test_family" in out


def _gaudi_paths(tree: Path) -> str:
    gaudi = gaudi_binary()
    assert gaudi is not None, "no gaudi beside the running interpreter"
    result = subprocess.run(
        [str(gaudi), "check", str(tree), "--severity", "error", "--format", "text"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode in (0, 1), result.stdout + result.stderr
    return result.stdout


def test_gaudi_skips_scratch_but_still_reports_the_same_code_elsewhere(tmp_path: Path) -> None:
    shutil.copy(REPO / "gaudi.toml", tmp_path / "gaudi.toml")
    _write(tmp_path / "probe" / "linted.py", GAUDI_DECOY)
    for name in SCRATCH_DIRS:
        _write(tmp_path / name / "probe" / "skipped.py", GAUDI_DECOY)
    out = _gaudi_paths(tmp_path)
    assert "linted.py" in out, f"the decoy cannot fire, so the exclusion is unproven:\n{out}"
    assert "skipped.py" not in out, out


def test_no_tracked_python_lives_in_scratch() -> None:
    """The gaudi exclude is safe only while every Python file there is untracked."""
    result = subprocess.run(
        ["git", "ls-files", "--", *(f"{name}/*.py" for name in SCRATCH_DIRS)],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout == "", f"tracked Python under an excluded directory escapes gaudi:\n{result.stdout}"
