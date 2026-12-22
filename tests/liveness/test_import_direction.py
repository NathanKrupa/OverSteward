# ABOUTME: Pins that the liveness package's imports run one way, judged by gaudi's DEP-001 itself.
# ABOUTME: A planted back-import is the negative fixture proving the check can fail.

"""OS#888: the liveness modules must not import each other in a circle.

Gaudi names modules relative to the path it scans, so it sees an
``oversteward.*`` cycle only when that path is the import root. The package is
copied into a source root of its own: the whole of ``src/`` takes gaudi most of
a minute, this package about a second.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from oversteward.gaudi_binary import gaudi_binary

PACKAGE = Path(__file__).resolve().parents[2] / "src" / "oversteward" / "liveness"


def _source_root(tmp_path: Path) -> Path:
    root = tmp_path / "src"
    shutil.copytree(
        PACKAGE, root / "oversteward" / "liveness", ignore=shutil.ignore_patterns("__pycache__")
    )
    return root


def _gaudi_errors(root: Path) -> subprocess.CompletedProcess[str]:
    binary = gaudi_binary()
    assert binary is not None, "no gaudi beside this interpreter: nothing was checked"
    return subprocess.run(
        [str(binary), "check", str(root), "--severity", "error", "--exit-code"],
        capture_output=True,
        text=True,
        check=False,
    )


def test_liveness_modules_import_one_way(tmp_path):
    result = _gaudi_errors(_source_root(tmp_path))
    assert "DEP-001" not in result.stdout, result.stdout
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_planted_back_import_is_reported(tmp_path):
    root = _source_root(tmp_path)
    with (root / "oversteward" / "liveness" / "models.py").open("a", encoding="utf-8") as models:
        models.write("\nfrom oversteward.liveness.check import sweep\n")
    result = _gaudi_errors(root)
    assert "DEP-001" in result.stdout, result.stdout + result.stderr
    assert result.returncode == 1
