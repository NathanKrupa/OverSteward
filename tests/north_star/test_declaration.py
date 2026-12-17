# ABOUTME: Tests for the north-star declaration reader — a declaring context, a silent one, and malformed keys.
# ABOUTME: A malformed declaration raises rather than reading as "declares none", so a typo never goes quiet.

from __future__ import annotations

from pathlib import Path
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

REPO_ROOT = Path(__file__).resolve().parents[2]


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
