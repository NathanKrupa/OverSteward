# ABOUTME: Tests for the `North star:` line matcher and the dispatch preflight notice (OS#892).
# ABOUTME: The matcher returns the named row or None; only a declared north star gets a notice.

from __future__ import annotations

import pytest

from oversteward.intake.north_star import north_star_line, north_star_notice
from oversteward.north_star import NorthStar

from .conftest import issue

STAR = NorthStar(repo="aigranthelper", branch="staging", doc="docs/north-star.md", scorecard=None)


@pytest.mark.parametrize(
    ("body", "row"),
    [
        ("North star: Match quality", "Match quality"),
        ("**North star:** hygiene", "hygiene"),
        ("- North star: ops", "ops"),
        ("Capability: ag.studio\nnorth star: Match quality", "Match quality"),
        ("> **North star**: Coverage", "Coverage"),
        ("**North star: Match quality**", "Match quality"),
        ("North star: Match quality  \r", "Match quality"),
        ("North star: `hygiene`", "hygiene"),
        ("North star: _ops_", "ops"),
        ("- **North star:** `Match quality`", "Match quality"),
    ],
)
def test_a_named_row_matches_and_is_returned(body: str, row: str) -> None:
    assert north_star_line(body) == row


@pytest.mark.parametrize(
    "body",
    [
        "North star:",
        "North star:   ",
        "**North star:**",
        "- North star: **",
        "",
        "Capability: ag.studio",
        "The North star: Match quality is mid-sentence",
        "Northstar: Match quality",
    ],
)
def test_no_row_named_is_none(body: str) -> None:
    assert north_star_line(body) is None


def test_a_line_inside_a_fenced_code_block_does_not_match() -> None:
    body = "Example:\n```\nNorth star: Match quality\n```\n"
    assert north_star_line(body) is None


def test_a_tilde_fence_hides_the_line_too() -> None:
    assert north_star_line("~~~md\nNorth star: ops\n~~~") is None


def test_a_line_after_the_fence_closes_matches() -> None:
    body = "```\nNorth star: Example row\n```\nNorth star: Match quality"
    assert north_star_line(body) == "Match quality"


def test_a_fence_closes_only_on_its_own_character_and_length() -> None:
    # A ``` line does not close a ```` fence, and ~~~ does not close ```.
    assert north_star_line("````\n```\nNorth star: inside\n````") is None
    assert north_star_line("```\n~~~\nNorth star: inside\n```") is None


def test_an_info_string_line_inside_a_fence_does_not_close_it() -> None:
    assert north_star_line("```\n```python\nNorth star: inside\n```") is None


@pytest.mark.parametrize(
    "body",
    [
        "- Example:\n    ```\n    North star: Match quality\n    ```",
        "> ```\n> North star: Match quality\n> ```",
        "- ```\n  North star: Match quality\n  ```",
        "1. ~~~\n   North star: ops\n   ~~~",
    ],
    ids=["list-indented", "blockquote", "list-marker", "numbered-tilde"],
)
def test_a_fence_inside_a_list_item_or_blockquote_hides_the_line(body: str) -> None:
    assert north_star_line(body) is None


def test_a_line_after_a_blockquote_fence_closes_matches() -> None:
    assert north_star_line("> ```\n> North star: inside\n> ```\nNorth star: ops") == "ops"


def test_an_unclosed_fence_hides_the_rest_of_the_body() -> None:
    assert north_star_line("```\nNorth star: Match quality") is None


def test_the_first_named_row_wins() -> None:
    assert north_star_line("North star: Coverage\nNorth star: ops") == "Coverage"


# --- the notice -------------------------------------------------------------


def test_a_declared_repo_issue_without_the_line_gets_a_notice() -> None:
    notice = north_star_notice(issue(10, body="Capability: ag.studio"), STAR)
    assert notice is not None
    assert "aigranthelper#10" in notice
    assert "North star:" in notice
    assert "never a refusal" in notice


def test_a_repo_with_no_declaration_gets_no_notice() -> None:
    assert north_star_notice(issue(10, body="Capability: ag.studio"), None) is None


def test_an_issue_naming_a_row_gets_no_notice() -> None:
    assert north_star_notice(issue(10, body="North star: Match quality"), STAR) is None


def test_a_line_only_in_a_code_block_still_gets_the_notice() -> None:
    body = "```\nNorth star: Match quality\n```"
    assert north_star_notice(issue(10, body=body), STAR) is not None
