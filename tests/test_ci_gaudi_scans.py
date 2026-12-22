# ABOUTME: Runs CI's own gaudi commands on a small checkout holding an import cycle.
# ABOUTME: One of them has to see it: a scan of the repo root resolves no absolute import under src/ (OS#921).

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

from oversteward.gaudi_binary import gaudi_binary

REPO_ROOT = Path(__file__).resolve().parents[1]
CI = REPO_ROOT / ".github" / "workflows" / "ci.yml"
CI_GAUDI = "uv run gaudi check "


def _steps() -> list[dict]:
    """The steps of CI's suite job that check with gaudi, in order."""
    steps = yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]["check"]["steps"]
    return [step for step in steps if CI_GAUDI in step.get("run", "")]


def _scans() -> list[list[str]]:
    """The words after `gaudi` of each check those steps run, in order."""
    lines = [line.strip() for step in _steps() for line in step["run"].splitlines()]
    return [line.split()[3:] for line in lines if line.startswith(CI_GAUDI)]


def _checkout(root: Path, b_imports: str) -> Path:
    package = root / "src" / "pkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "a.py").write_text("from pkg import b\n\nNAME = b.__name__\n", encoding="utf-8")
    (package / "b.py").write_text(f"{b_imports}\n\nLABEL = 'b'\n", encoding="utf-8")
    return root


def _run(root: Path, scan: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(gaudi_binary()), *scan], cwd=root, capture_output=True, text=True, check=False
    )


def test_ci_scans_the_tree_and_then_src_each_on_a_line_that_can_fail_the_step():
    """A command joined to another by `||`, `;` or a pipe would not match whole."""
    gate = ["--severity", "error", "--exit-code"]
    assert _scans() == [["check", ".", *gate], ["check", "src/", *gate]]


def test_each_scan_ends_a_step_that_nothing_switches_off():
    """The last command's exit code is the step's, unless a key overrides it."""
    for step in _steps():
        assert step.keys() == {"name", "run"}, step["name"]
        assert step["run"].splitlines()[-1].startswith(CI_GAUDI), step["name"]
        assert "set +e" not in step["run"], step["name"]


@pytest.fixture
def cycle(tmp_path):
    return _checkout(tmp_path, "from pkg import a")


def test_only_the_scan_of_src_sees_a_cycle_of_absolute_imports(cycle):
    root_scan, src_scan = (_run(cycle, scan) for scan in _scans())
    assert root_scan.returncode == 0, root_scan.stdout
    assert src_scan.returncode == 1, src_scan.stdout + src_scan.stderr
    assert "DEP-001" in src_scan.stdout


def test_both_scans_pass_the_same_package_without_the_cycle(tmp_path):
    clean = _checkout(tmp_path, "import json")
    for scan in _scans():
        done = _run(clean, scan)
        assert done.returncode == 0, done.stdout + done.stderr
