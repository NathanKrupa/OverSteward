# ABOUTME: Tests for the north-star declaration (OS#893): the reader in oversteward.north_star and its CLI lookup.
# ABOUTME: A malformed key raises, and the CLI exits 0 declared, 1 declares none, 2 unknown repo or malformed.

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

from oversteward.north_star import (
    NorthStar,
    NorthStarDeclarationError,
    UnknownContextError,
    north_star_for,
    north_stars,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _registry(*contexts: dict[str, Any]) -> dict[str, Any]:
    return {"version": 2, "contexts": list(contexts)}


def _ctx(cid: str, **extra: Any) -> dict[str, Any]:
    return {"id": cid, "repo": f"https://github.com/NathanKrupa/{cid}.git", "branch": "main", **extra}


DECLARING = _ctx("spider", branch="staging", north_star={"doc": "docs/designs/vision.md"})
SILENT = _ctx("helper")


def test_a_declaring_context_returns_its_doc_and_branch() -> None:
    star = north_star_for(_registry(SILENT, DECLARING), "spider")
    assert star == NorthStar(repo="spider", branch="staging", doc="docs/designs/vision.md", scorecard=None)


def test_a_context_without_the_key_declares_none() -> None:
    assert north_star_for(_registry(SILENT, DECLARING), "helper") is None


def test_a_declared_scorecard_command_is_returned() -> None:
    ctx = _ctx("spider", north_star={"doc": "d.md", "scorecard": "spider dev north-star-scorecard --json"})
    star = north_star_for(_registry(ctx), "spider")
    assert star is not None
    assert star.scorecard == "spider dev north-star-scorecard --json"


def test_the_github_full_name_finds_the_context_too() -> None:
    star = north_star_for(_registry(SILENT, DECLARING), "NathanKrupa/Spider")
    assert star is not None and star.repo == "spider"


def test_an_unknown_context_is_refused_not_read_as_declaring_none() -> None:
    with pytest.raises(UnknownContextError, match="no-such-repo"):
        north_star_for(_registry(SILENT, DECLARING), "no-such-repo")


@pytest.mark.parametrize(
    ("declaration", "complaint"),
    [
        ("docs/vision.md", "mapping"),
        ({}, "doc"),
        ({"doc": ""}, "doc"),
        ({"doc": 7}, "doc"),
        ({"doc": "/home/natha/grantspider/docs/vision.md"}, "relative"),
        ({"doc": "../elsewhere/vision.md"}, "relative"),
        ({"doc": "d.md", "scorcard": "x --json"}, "scorcard"),
        ({"doc": "d.md", "scorecard": ""}, "scorecard"),
        ({"doc": "d.md", "scorecard": ["x", "--json"]}, "scorecard"),
    ],
    ids=[
        "not-a-mapping",
        "doc-missing",
        "doc-empty",
        "doc-not-text",
        "doc-absolute",
        "doc-escapes-checkout",
        "unknown-key",
        "scorecard-empty",
        "scorecard-not-text",
    ],
)
def test_a_malformed_declaration_raises_naming_the_context(declaration: Any, complaint: str) -> None:
    registry = _registry(_ctx("spider", north_star=declaration))
    with pytest.raises(NorthStarDeclarationError, match=complaint) as caught:
        north_star_for(registry, "spider")
    assert "spider" in str(caught.value)


def test_north_stars_lists_only_declaring_contexts_in_registry_order() -> None:
    other = _ctx("crawler", north_star={"doc": "VISION.md"})
    stars = north_stars(_registry(DECLARING, SILENT, other))
    assert [s.repo for s in stars] == ["spider", "crawler"]


def test_north_stars_raises_on_any_malformed_declaration() -> None:
    bad = _ctx("crawler", north_star={"doc": ""})
    with pytest.raises(NorthStarDeclarationError, match="crawler"):
        north_stars(_registry(DECLARING, SILENT, bad))


# --- the real registry -------------------------------------------------------


def _real_registry() -> dict[str, Any]:
    return yaml.safe_load((REPO_ROOT / "registry.yaml").read_text(encoding="utf-8"))


def test_every_declaration_in_registry_yaml_is_well_formed() -> None:
    assert north_stars(_real_registry()), "registry.yaml declares no north star; the cards' lookup finds nothing"


def test_grantspider_declares_its_vision_doc() -> None:
    star = north_star_for(_real_registry(), "grantspider")
    assert star is not None
    assert star.doc == "docs/designs/north-star-vision.md"
    assert star.branch == "staging"


def test_grantspider_declares_a_json_scorecard_command() -> None:
    star = north_star_for(_real_registry(), "grantspider")
    assert star is not None and star.scorecard is not None
    words = star.scorecard.split()
    assert words[:3] == ["grantspider", "dev", "north-star-scorecard"]
    assert "--json" in words


# --- the CLI lookup the cards name: `scripts/registry.py north-star <repo>` ---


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


def test_a_declared_scorecard_is_printed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    registry = tmp_path / "registry.yaml"
    registry.write_text(
        "version: 2\ncontexts:\n  - id: spider\n    branch: staging\n    north_star:\n"
        "      doc: d.md\n      scorecard: spider dev north-star-scorecard --json\n",
        encoding="utf-8",
    )
    assert _script()._cli(["north-star", "spider"], registry_path=registry) == 0
    out = capsys.readouterr().out.splitlines()
    assert "scorecard=spider dev north-star-scorecard --json" in out


def test_an_undeclared_scorecard_prints_no_scorecard_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    registry = tmp_path / "registry.yaml"
    registry.write_text(
        "version: 2\ncontexts:\n  - id: spider\n    branch: staging\n    north_star:\n"
        "      doc: d.md\n",
        encoding="utf-8",
    )
    assert _script()._cli(["north-star", "spider"], registry_path=registry) == 0
    out = capsys.readouterr().out.splitlines()
    assert "doc=d.md" in out
    assert not [line for line in out if line.startswith("scorecard=")]
