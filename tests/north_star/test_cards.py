# ABOUTME: Pins that the grantspider-dev, architect and reviewer cards look up a repo's north star (OS#893).
# ABOUTME: The architect and reviewer key off the registry declaration only, never a hard-coded GS path.

"""The three cards that judge a change against a repo's north star.

Each card names the registry lookup (`scripts/registry.py north-star <repo>`,
over the `north_star:` key in `registry.yaml`), so a repo gains the behaviour by
declaring a doc. GrantSpider's own card may name its doc; the architect and the
reviewer serve every repo, so a GrantSpider path written into either would
apply GrantSpider's doctrine to a repo that declared something else, or none.
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
AGENTS = REPO_ROOT / "shared" / "agents"

GRANTSPIDER_DEV = AGENTS / "grantspider-dev.md"
ARCHITECT = AGENTS / "architect.md"
REVIEWER = AGENTS / "adversarial-reviewer.md"

LOOKUP = "scripts/registry.py north-star"
DECLARATION = "`north_star:` key"
GS_DOC = "docs/designs/north-star-vision.md"


def _prose(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


@pytest.mark.parametrize("card", [GRANTSPIDER_DEV, ARCHITECT, REVIEWER], ids=lambda p: p.stem)
def test_each_card_names_the_registry_lookup(card: Path) -> None:
    prose = _prose(card)
    assert LOOKUP in prose, f"{card.name} does not name the north-star lookup"
    assert DECLARATION in prose and "registry.yaml" in prose, (
        f"{card.name} does not say the doc is declared in registry.yaml"
    )


@pytest.mark.parametrize("card", [ARCHITECT, REVIEWER], ids=lambda p: p.stem)
def test_the_generic_cards_hard_code_no_repo_doc(card: Path) -> None:
    assert GS_DOC not in _prose(card), f"{card.name} hard-codes GrantSpider's north-star doc"


def test_the_grantspider_card_reads_the_principles_and_the_scorecard_row() -> None:
    prose = _prose(GRANTSPIDER_DEV)
    assert f"{LOOKUP} grantspider" in prose
    assert f"`{GS_DOC}`" in prose
    assert "Read §3, the seven anti-slop principles, before you plan" in prose
    assert "the §2 scorecard row your issue's `North star:` line names" in prose


def test_the_architect_states_the_row_and_red_teams_the_principles() -> None:
    prose = _prose(ARCHITECT)
    assert "when the repo declares a north star, the scorecard row the plan moves" in prose
    assert "When the repo declares a north star: which scorecard row does the plan move" in prose
    assert "Which of the doc's anti-slop principles does it break?" in prose


def test_the_reviewer_catalogue_entry_and_its_worked_example() -> None:
    prose = _prose(REVIEWER)
    assert "16. **A second path, or a producer nothing reads, in a repo with a north star.**" in prose
    assert (
        "is a `defect` unless the change names the path it retires or the consumer that reads it"
        in prose
    )
    # Both halves of the worked example: the finding, and the same change cleared.
    assert 'neither its issue nor its diff names the path it retires: a `defect`' in prose
    assert "names the existing path it retires: no finding." in prose
    # Exit 2 of the lookup must never be read as "declares none".
    assert "exit 2 means the lookup failed" in prose
