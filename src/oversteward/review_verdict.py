# ABOUTME: Parses and judges the adversarial reviewer's verdict block in a PR body.
# ABOUTME: Missing, malformed and BLOCK are all red — only a well-formed PASS certifies anything.

"""The blocking verdict the adversarial reviewer writes into the PR body (OS#428).

The block is fenced with the info string ``reviewer-verdict`` rather than being
prose, for one reason: prose is satisfiable by writing prose. "The reviewer said
it looks fine" is a sentence an author can produce without a reviewer having
run, and a gate that accepts it is decoration. A fenced block with three
required keys and an internal-consistency rule is still forgeable, but it can no
longer be produced *by accident* or by a hurried summary — and forging it is a
recorded lie in the PR body rather than an omission nobody can see.

Consistency is checked because a fabricated block tends to be inconsistent:
``PASS`` with two findings, or ``BLOCK`` with none. Those are refused as
malformed rather than read charitably.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

EXIT_OK = 0
EXIT_VIOLATIONS = 1
EXIT_COULD_NOT_LOOK = 2
EXIT_NOT_APPLICABLE = 3

#: The instant the CI job that runs this gate was opened as a pull request —
#: PR#443's own ``created_at`` (OS#437). A PR opened at or before it cannot have
#: carried a verdict for a gate that did not yet exist, so the gate does not
#: govern it.
#:
#: This is a cutoff, not a bypass, and the difference is the point. A bypass is
#: per-PR and available to whoever wants it — a label, a magic phrase, a skip
#: flag — so the cheapest response to a red gate is always to use it. A cutoff
#: is one fixed instant that nobody can move without this file's history
#: recording it, it grants nothing to any PR opened from now on, and it shrinks
#: to nothing as the affected PRs merge. It is refused a future value by
#: ``tests/review/test_verdict_gate_scope.py``, because a cutoff ahead of `now`
#: exempts every PR that will ever exist — and pinned to this exact literal by
#: the same file, because that future-value guard misses a move *forward inside
#: the past*, which is the one direction that widens the exempt window (OS#444).
GATE_LIVE_FROM = "2026-09-02T02:40:24+00:00"

BLOCK = "BLOCK"
PASS = "PASS"
PASS_WITH_FINDINGS = "PASS-WITH-FINDINGS"

#: Ordered worst-first; the reviewer picks exactly one.
VERDICTS = (BLOCK, PASS_WITH_FINDINGS, PASS)

FENCE = "reviewer-verdict"
UNKNOWN = "unknown"

_BLOCK_RE = re.compile(rf"^```{FENCE}\s*$(?P<body>.*?)^```\s*$", re.MULTILINE | re.DOTALL)
_KEY_RE = re.compile(r"^(?P<key>[a-z_]+):\s*(?P<value>.*?)\s*$", re.MULTILINE)

_REQUIRED_KEYS = ("verdict", "findings", "tokens")

#: The document that states the block's schema; every parse error names it.
BRIEF = "shared/agents/adversarial-reviewer.md"

#: Digits only: ``int()`` alone would also read ``-5``, ``+7`` and ``44_900``.
_WHOLE_NUMBER_RE = re.compile(r"[0-9]+")

#: ``unknown``, alone or followed by one note in parentheses (OS#655).
_UNKNOWN_TOKENS_RE = re.compile(rf"{UNKNOWN}(?: \(.*\S.*\))?")

#: One finding as the brief has it written: a number, then its class in brackets
#: on the same line. The class is required because a reviewer's narrative also
#: numbers things that are not findings, such as the checks it ran. Bold, a
#: heading, a bullet, a quote mark or an indent may wrap the number.
_FINDING_RE = re.compile(
    r"^[ \t>]*(?:#{1,6}[ \t]+|[-*][ \t]+)?\**(?P<number>\d+)[.)](?=[ \t*])"
    r"[^\n]*?\[(?:hole|defect|pin|doc)\b[^\]\n]*\]",
    re.MULTILINE | re.IGNORECASE,
)


class MissingVerdictError(RuntimeError):
    """The PR body carries no reviewer verdict block at all."""


class MalformedVerdictError(RuntimeError):
    """A verdict block exists but does not say something a gate can act on."""


@dataclass(frozen=True)
class Verdict:
    """One reviewer verdict, as read from a PR body."""

    verdict: str
    findings: int
    tokens: int | None

    @property
    def blocking(self) -> bool:
        return self.verdict == BLOCK


def _malformed(problem: str) -> MalformedVerdictError:
    """What is wrong with the block, and where its schema is written down (OS#468)."""
    return MalformedVerdictError(f"{problem} The block's schema: {BRIEF} § Your output.")


def _parse_tokens(raw: str) -> int | None:
    """The token cost, or None for ``unknown`` with or without its parenthesised note."""
    if _UNKNOWN_TOKENS_RE.fullmatch(raw):
        return None
    if _WHOLE_NUMBER_RE.fullmatch(raw):
        return int(raw)
    raise _malformed(
        f"tokens must be a whole number, {UNKNOWN!r} or '{UNKNOWN} (<note>)', got {raw!r}."
    )


def numbered_findings(text: str) -> int:
    """How many distinct numbered findings ``text`` lists.

    A PR body may withhold findings (playbook step 15a), so the CI gate never
    asks this; only the assembler does, of the file a re-review verifies against.
    """
    return len({int(match.group("number")) for match in _FINDING_RE.finditer(text)})


def _check_consistency(verdict: str, findings: int) -> None:
    """Refuse a block whose own two halves disagree — the fabrication signature."""
    if verdict == PASS and findings != 0:
        raise _malformed(
            f"verdict is {PASS} but findings is {findings}. A PASS reports no findings; "
            f"use {PASS_WITH_FINDINGS}."
        )
    if verdict == PASS_WITH_FINDINGS and findings == 0:
        raise _malformed(
            f"verdict is {PASS_WITH_FINDINGS} but findings is 0. Use {PASS}."
        )
    if verdict == BLOCK and findings == 0:
        raise _malformed(
            f"verdict is {BLOCK} but findings is 0. A block must name what blocks it."
        )


def parse_verdict(body: str) -> Verdict:
    """The verdict block in ``body``, or an exception naming what is wrong with it."""
    matches = _BLOCK_RE.findall(body)
    if not matches:
        raise MissingVerdictError(
            f"no ```{FENCE} block in the PR body. Run the adversarial reviewer "
            f"({BRIEF}) and paste its verdict."
        )
    if len(matches) > 1:
        raise _malformed(
            f"{len(matches)} ```{FENCE} blocks in the PR body. Exactly one verdict "
            "governs a PR; two mean an earlier verdict was left standing."
        )
    fields = {m.group("key"): m.group("value") for m in _KEY_RE.finditer(matches[0])}
    missing = [key for key in _REQUIRED_KEYS if key not in fields]
    if missing:
        raise _malformed(f"verdict block is missing: {', '.join(missing)}.")

    verdict = fields["verdict"]
    if verdict not in VERDICTS:
        raise _malformed(f"unknown verdict {verdict!r}; expected one of {', '.join(VERDICTS)}.")
    try:
        findings = int(fields["findings"])
    except ValueError as exc:
        raise _malformed(
            f"findings must be a whole number, got {fields['findings']!r}."
        ) from exc
    if findings < 0:
        raise _malformed(f"findings cannot be negative, got {findings}.")

    tokens = _parse_tokens(fields["tokens"])
    _check_consistency(verdict, findings)
    return Verdict(verdict=verdict, findings=findings, tokens=tokens)


def has_verdict_block(body: str) -> bool:
    """Whether ``body`` carries a verdict block at all, well-formed or not.

    The distinction non-retroactivity turns on: a PR that predates the gate can
    be excused for carrying *no* verdict, but a block that is present has been
    written by someone and must be read.
    """
    return _BLOCK_RE.search(body) is not None


def governs(created_at: str | None) -> bool:
    """Whether this gate governs a PR opened at ``created_at`` (ISO 8601).

    Fails closed. The exemption is granted only on a timestamp that could
    actually be read *and* that is at or before :data:`GATE_LIVE_FROM`; an
    absent, empty or unparseable one is governed, so "I could not tell how old
    it is" can never widen into a bypass.
    """
    if not created_at:
        return True
    try:
        opened = datetime.fromisoformat(created_at)
    except ValueError:
        return True
    return opened > datetime.fromisoformat(GATE_LIVE_FROM)


def judge(body: str | None) -> tuple[int, str]:
    """An exit code and a human sentence for one PR body.

    ``None`` is "the body could not be read", which exits 2 — distinct from
    both a pass and a failure, because a gate that could not look must not
    print what a clean run prints.
    """
    if body is None:
        return EXIT_COULD_NOT_LOOK, "could not read the PR body"
    try:
        parsed = parse_verdict(body)
    except MissingVerdictError as exc:
        return EXIT_VIOLATIONS, str(exc)
    except MalformedVerdictError as exc:
        return EXIT_VIOLATIONS, str(exc)
    if parsed.blocking:
        return EXIT_VIOLATIONS, (
            f"reviewer returned {BLOCK} with {parsed.findings} finding(s). "
            "Fix them and re-review on the delta; the loop is three rounds, and a third BLOCK "
            "escalates to Nathan via needs-input."
        )
    return EXIT_OK, parsed.verdict


def judge_pull_request(body: str | None, created_at: str | None) -> tuple[int, str]:
    """An exit code and a sentence for one PR, given when the PR was opened.

    Judging comes first and the cutoff is only a fallback, because
    non-retroactivity exists to excuse an *absent* verdict — not to swallow a
    present one. A PR opened before :data:`GATE_LIVE_FROM` whose body carries an
    explicit ``BLOCK`` is refusing itself, and answering NOT APPLICABLE to that
    would report a recorded refusal as an unjudged skip (OS#444).

    So the exemption fires on exactly one shape: no verdict block in the body
    *and* a creation time at or before the cutoff. Everything else is judged on
    its merits, including a predating PR carrying a well-formed ``PASS`` — that
    exits 0, the pass it is, because the NOT APPLICABLE message says "nothing
    was judged" and that sentence has to stay true. A malformed block on a
    predating PR is judged too: something was written, and the gate reads it.
    """
    code, message = judge(body)
    absent = body is not None and not has_verdict_block(body)
    if code == EXIT_VIOLATIONS and absent and not governs(created_at):
        return EXIT_NOT_APPLICABLE, (
            f"this PR was opened at {created_at}, at or before the gate went "
            f"live ({GATE_LIVE_FROM}). Nothing was judged."
        )
    return code, message


def render_template(
    verdict: str | None, *, findings: int | None, tokens: int | None
) -> str:
    """The verdict block, for the agent card and for tests.

    Called with ``None`` it renders the unfilled placeholder form, which the
    parser must reject — a copy-pasted template certifies nothing.
    """
    return (
        "## Adversarial review\n\n"
        f"```{FENCE}\n"
        f"verdict: {verdict if verdict is not None else '<BLOCK|PASS-WITH-FINDINGS|PASS>'}\n"
        f"findings: {findings if findings is not None else '<N>'}\n"
        f"tokens: {tokens if tokens is not None else '<N or unknown>'}\n"
        "```\n"
    )
