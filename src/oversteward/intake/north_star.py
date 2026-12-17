# ABOUTME: The `North star:` line on an issue or PR body: the scorecard row the work moves (OS#892).
# ABOUTME: Pure MIDDLE service: body text in, the named row (or None) out; plus the dispatch notice.

"""Read the ``North star:`` line a body carries, and word the preflight notice.

A repo that declares a north star in ``registry.yaml`` (OS#893) asks each issue
to name the success-scorecard row it moves — ``North star: Match quality`` — or
``hygiene`` / ``ops`` for maintenance that serves no single row. The dispatch
preflight warns when the line is missing and never refuses (OS#892), and the
weekly north-star review lists the line each merged PR carries (OS#891). Both
read it through :func:`north_star_line`, so the two never disagree about what
counts as a line.

The line is matched the way the Capability line is (OS#640): leading
whitespace, ``>``, ``*`` and ``-`` are allowed, so a list item or a bold label
counts; ``North star:`` with nothing after it does not. A line inside a fenced
code block is an example, not a declaration, and is skipped, including a fence
opened inside a blockquote or a list item, at any indent.
"""

from __future__ import annotations

import re

from oversteward.intake.models import IntakeIssue
from oversteward.north_star import NorthStar

#: The label as an issue carries it; also how the notice names the missing line.
LABEL = "North star:"

_LINE = re.compile(
    r"^[\s>*-]*\**north[ \t]+star\**[ \t]*:[^0-9A-Za-z]*(?P<row>[0-9A-Za-z].*)$", re.IGNORECASE
)
#: A fence after any blockquote, indent or list-marker prefix; ``rest`` is what follows it.
_FENCE = re.compile(r"^[ \t>]*(?:(?:[-*+]|\d+[.)])[ \t]+)?(?P<fence>`{3,}|~{3,})(?P<rest>.*)$")
#: Markdown wrapping a row may carry after it: emphasis and code spans.
_TRAILING = " \t*_`"


def north_star_line(body: str) -> str | None:
    """The scorecard row the body's first ``North star:`` line names, or None when it names none.

    Lines inside a fenced code block are never read. The row is returned as
    written, without the emphasis or code-span markup around it.
    """
    fence: str | None = None
    for line in body.splitlines():
        opened = _FENCE.match(line)
        if fence is not None:
            if opened and _closes(fence, opened):
                fence = None
            continue
        if opened:
            fence = opened.group("fence")
            continue
        match = _LINE.match(line)
        if match:
            return match.group("row").rstrip(_TRAILING)
    return None


def _closes(fence: str, opened: re.Match[str]) -> bool:
    """A closing fence repeats the opening's character, at least as long, with nothing after it."""
    candidate = opened.group("fence")
    return (
        candidate[0] == fence[0]
        and len(candidate) >= len(fence)
        and not opened.group("rest").strip()
    )


def north_star_notice(issue: IntakeIssue, star: NorthStar | None) -> str | None:
    """The notice for ``issue``; None if its repo declares no north star or it names a row."""
    if star is None or north_star_line(issue.body) is not None:
        return None
    return (
        f"NOTICE: {issue.repo}#{issue.number} names no `{LABEL} <row>` line, and "
        f"{issue.repo} declares a north star ({star.doc}). Name the scorecard row it moves, "
        "or `hygiene` / `ops`. A notice, never a refusal: the dispatch goes on."
    )
