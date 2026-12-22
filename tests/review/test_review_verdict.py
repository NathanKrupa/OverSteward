# ABOUTME: Tests for review_verdict — parsing and judging the reviewer's blocking verdict block.
# ABOUTME: A missing block, a malformed one, and a BLOCK must all be red; only a real PASS is green.

from __future__ import annotations

from pathlib import Path

import pytest

from oversteward.review_verdict import (
    BRIEF,
    EXIT_COULD_NOT_LOOK,
    EXIT_OK,
    EXIT_VIOLATIONS,
    BLOCK,
    PASS,
    PASS_WITH_FINDINGS,
    MalformedVerdictError,
    MissingVerdictError,
    Verdict,
    judge,
    numbered_findings,
    parse_verdict,
    render_template,
)


REPO_ROOT = Path(__file__).resolve().parents[2]


def _body(verdict: str = PASS, findings: int = 0, tokens: str = "41200", extra: str = "") -> str:
    return (
        "Closes #428\n\n## Summary\nSomething.\n\n"
        "## Adversarial review\n\n"
        "```reviewer-verdict\n"
        f"verdict: {verdict}\n"
        f"findings: {findings}\n"
        f"tokens: {tokens}\n"
        f"{extra}"
        "```\n\nmore prose\n"
    )


class TestParsing:
    def test_reads_the_three_required_keys(self):
        parsed = parse_verdict(_body(PASS_WITH_FINDINGS, 2, "1234"))
        assert parsed == Verdict(verdict=PASS_WITH_FINDINGS, findings=2, tokens=1234)

    def test_a_body_with_no_block_is_missing_not_malformed(self):
        with pytest.raises(MissingVerdictError):
            parse_verdict("Closes #428\n\nno review happened here\n")

    def test_prose_naming_the_verdict_words_is_not_a_verdict_block(self):
        # An author who writes "the reviewer said PASS" has not run the
        # reviewer. Only the fenced block counts.
        with pytest.raises(MissingVerdictError):
            parse_verdict("The adversarial reviewer returned PASS with 0 findings.\n")

    @pytest.mark.parametrize(
        "extra_removed",
        ["verdict", "findings", "tokens"],
    )
    def test_a_block_missing_a_required_key_is_malformed(self, extra_removed):
        body = _body()
        broken = "\n".join(
            line for line in body.splitlines() if not line.startswith(f"{extra_removed}:")
        )
        with pytest.raises(MalformedVerdictError):
            parse_verdict(broken)

    def test_an_unknown_verdict_word_is_malformed(self):
        with pytest.raises(MalformedVerdictError):
            parse_verdict(_body("LGTM"))

    def test_a_non_numeric_findings_count_is_malformed(self):
        with pytest.raises(MalformedVerdictError):
            parse_verdict(_body(PASS, "many"))

    def test_unknown_token_cost_is_allowed_because_it_is_not_always_reported(self):
        assert parse_verdict(_body(PASS, 0, "unknown")).tokens is None

    @pytest.mark.parametrize(
        "tokens", ["unknown (self-estimate ~75000)", "unknown (harness count (not shown to me))"]
    )
    def test_an_annotated_unknown_token_cost_reads_as_unknown(self, tokens):
        assert parse_verdict(_body(PASS, 0, tokens)).tokens is None

    @pytest.mark.parametrize(
        "tokens",
        [
            "unknown ~75000",
            "unknown (",
            "unknown ()",
            "unknown ( )",
            "unknown (a) b",
            "unknown(a)",
            "unknowns (a)",
            "75000 (estimate)",
            "-5",
            "+7",
            "44_900",
            "about 75000",
            "n/a",
            "(unknown)",
        ],
    )
    def test_any_other_token_value_is_still_malformed(self, tokens):
        with pytest.raises(MalformedVerdictError, match="tokens must be"):
            parse_verdict(_body(PASS, 0, tokens))

    def test_a_second_block_is_refused_rather_than_the_first_silently_winning(self):
        doubled = _body(BLOCK, 3) + _body(PASS, 0)
        with pytest.raises(MalformedVerdictError):
            parse_verdict(doubled)


class TestInternalConsistency:
    def test_a_pass_claiming_findings_is_malformed(self):
        with pytest.raises(MalformedVerdictError):
            parse_verdict(_body(PASS, 2))

    def test_pass_with_findings_claiming_none_is_malformed(self):
        with pytest.raises(MalformedVerdictError):
            parse_verdict(_body(PASS_WITH_FINDINGS, 0))

    def test_a_block_must_name_at_least_one_finding(self):
        with pytest.raises(MalformedVerdictError):
            parse_verdict(_body(BLOCK, 0))


class TestJudge:
    def test_a_clean_pass_is_green(self):
        assert judge(_body(PASS, 0)) == (EXIT_OK, PASS)

    def test_pass_with_findings_is_green_because_findings_are_not_blockers(self):
        assert judge(_body(PASS_WITH_FINDINGS, 2))[0] == EXIT_OK

    def test_a_block_is_red(self):
        assert judge(_body(BLOCK, 1))[0] == EXIT_VIOLATIONS

    def test_a_missing_block_is_red_not_skipped(self):
        assert judge("no review block at all")[0] == EXIT_VIOLATIONS

    def test_a_malformed_block_is_red(self):
        assert judge(_body("LGTM"))[0] == EXIT_VIOLATIONS

    def test_an_unreadable_body_could_not_look_and_says_so_distinctly(self):
        assert judge(None)[0] == EXIT_COULD_NOT_LOOK

    def test_could_not_look_never_shares_an_exit_code_with_a_pass(self):
        assert EXIT_COULD_NOT_LOOK not in (EXIT_OK, EXIT_VIOLATIONS)


class TestTemplate:
    def test_the_rendered_template_is_itself_parseable(self):
        # A template the gate would reject teaches the wrong shape to every
        # author who copies it.
        parsed = parse_verdict(render_template(PASS_WITH_FINDINGS, findings=1, tokens=100))
        assert parsed.verdict == PASS_WITH_FINDINGS

    def test_the_template_placeholder_form_is_not_accepted_as_a_real_verdict(self):
        # A copy-pasted, unfilled template must not certify anything.
        with pytest.raises((MalformedVerdictError, MissingVerdictError)):
            parse_verdict(render_template(None, findings=None, tokens=None))


class TestTheBriefAndTheParserAgree:
    """OS#468: the reviewer copies the brief's example, so the parser must read it."""

    def _brief(self) -> str:
        return (REPO_ROOT / BRIEF).read_text(encoding="utf-8")

    def test_the_briefs_own_example_block_parses(self):
        # parse_verdict refuses no block and two blocks, so this also pins that
        # the brief shows exactly one.
        assert parse_verdict(self._brief()) == Verdict(verdict=BLOCK, findings=1, tokens=44900)

    def test_the_briefs_own_finding_entry_is_one_the_parser_counts(self):
        entries = [line for line in self._brief().splitlines() if line.startswith("N. [")]
        assert len(entries) == 1
        assert numbered_findings(entries[0].replace("N.", "1.", 1)) == 1

    def test_the_brief_names_the_annotated_token_form_the_parser_accepts(self):
        assert "`unknown (<note>)`" in self._brief()

    @pytest.mark.parametrize(
        ("body", "names"),
        [
            ("no block here", "block"),
            (_body(PASS) + _body(PASS), "2 ```reviewer-verdict blocks"),
            (_body(PASS).replace("tokens:", "cost:"), "tokens"),
            (_body("LGTM"), "LGTM"),
            (_body(PASS, "many"), "findings"),
            (_body(PASS, -1), "findings"),
            (_body(PASS, 0, "n/a"), "tokens"),
            (_body(PASS, 2), "findings"),
            (_body(PASS_WITH_FINDINGS, 0), "findings"),
            (_body(BLOCK, 0), "findings"),
        ],
    )
    def test_every_parse_error_names_its_field_and_points_at_the_brief(self, body, names):
        with pytest.raises((MalformedVerdictError, MissingVerdictError)) as refused:
            parse_verdict(body)
        assert names in str(refused.value)
        assert BRIEF in str(refused.value)


class TestNumberedFindings:
    """OS#531: the list a re-review verifies, counted against the fence's own number."""

    @pytest.mark.parametrize(
        "line",
        [
            "1. [hole] `a.py:1` — x",
            "1) [pin] x",
            "**1. [defect] `a.py` — x**",
            "1. **[doc] `a.py` — x**",
            "1. `[pin]` x",
            "### 1. [defect] x",
            "> 1. [pin] quoted from a PR body",
            "  1. [Hole] indented, capitalised",
            "- 1. [doc] bulleted",
            "1. `a.py:1` [hole] the class after the path",
            "1. [defect — fixed in abc] annotated",
        ],
    )
    def test_the_shapes_a_finding_is_written_in_all_count(self, line):
        assert numbered_findings(f"prose\n\n{line}\n   proof: ran it\n") == 1

    @pytest.mark.parametrize(
        "line",
        [
            "1. Ran the suite: 40 passed.",
            "- [hole] a class with no number",
            "a [hole] in prose, 1. nothing",
            "1. [x] a ticked box",
            "1. [pinned] not a class",
            "3.12 [pin] a version, not an entry",
        ],
    )
    def test_a_line_that_is_not_a_numbered_classed_finding_does_not_count(self, line):
        assert numbered_findings(line) == 0

    def test_one_finding_restated_is_still_one(self):
        assert numbered_findings("1. [hole] x\n1. [hole] x, again\n") == 1

    def test_findings_on_consecutive_lines_and_across_blank_lines_all_count(self):
        assert numbered_findings("1. [hole] x\n2. [pin] y\n\n3. [doc] z\n") == 3
