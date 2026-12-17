# ABOUTME: Tests for `scripts/registry.py north-star <repo>` — the lookup the agent cards name (OS#893).
# ABOUTME: Exit 0 declared, 1 declares none, 2 unknown repo or malformed key: three answers, never collapsed.

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("registry_script", REPO_ROOT / "scripts" / "registry.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_declaring_repo_prints_its_doc_and_branch(capsys: pytest.CaptureFixture[str]) -> None:
    assert _script()._cli(["north-star", "grantspider"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "doc=docs/designs/north-star-vision.md" in out
    assert "branch=staging" in out


def test_the_github_full_name_is_accepted(capsys: pytest.CaptureFixture[str]) -> None:
    assert _script()._cli(["north-star", "NathanKrupa/grantspider"]) == 0
    assert "doc=docs/designs/north-star-vision.md" in capsys.readouterr().out


def test_a_repo_declaring_none_exits_1_and_prints_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    assert _script()._cli(["north-star", "oversteward"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "declares no north star" in captured.err


def test_an_unknown_repo_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert _script()._cli(["north-star", "no-such-repo"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "no-such-repo" in captured.err


def test_a_missing_repo_argument_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert _script()._cli(["north-star"]) == 2
    assert "Usage" in capsys.readouterr().err


def test_a_malformed_declaration_exits_2_not_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    registry = tmp_path / "registry.yaml"
    registry.write_text(
        "version: 2\ncontexts:\n  - id: spider\n    branch: main\n    north_star:\n      scorcard: x\n",
        encoding="utf-8",
    )
    assert _script()._cli(["north-star", "spider"], registry_path=registry) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Traceback" not in captured.err
    assert "spider" in captured.err
