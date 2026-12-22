# ABOUTME: Text rendering for the weekly north-star review and its record step — formatting only.
# ABOUTME: Every outcome names its count; a repo that was not measured never prints a table.

from __future__ import annotations

from datetime import datetime
from typing import Any

from oversteward.north_star.review import (
    MEASURED,
    NOT_CONFIGURED,
    NOT_DUE,
    UNREADABLE,
    PullLine,
    RepoReview,
    SweepResult,
)

NONE_DECLARED = (
    "North-star review: no registry.yaml context declares a north star — nothing configured to review."
)


def _day(moment: datetime | None) -> str:
    return moment.date().isoformat() if moment else "never"


def _cell(value: Any) -> str:
    return "-" if value is None else str(value)


def headline(result: SweepResult) -> str:
    total = len(result.reviews)
    due = total - result.count(NOT_DUE)
    return (
        f"North-star review: {total} repo(s) declare a north star — {due} due, "
        f"{result.count(NOT_DUE)} not due; {result.count(MEASURED)} measured, "
        f"{result.count(NOT_CONFIGURED)} not configured, {result.count(UNREADABLE)} unreadable."
    )


def _last(review: RepoReview) -> str:
    if review.last_reviewed is None:
        return "never reviewed"
    return f"last reviewed {_day(review.last_reviewed)}"


def _pull(item: PullLine) -> str:
    return f"    #{item.pull.number} {item.pull.title} — North star: {item.line}"


def _measured(review: RepoReview) -> list[str]:
    target, scorecard = review.target, review.scorecard
    lines = [
        f"{review.repo}: due ({_last(review)}) — doc {target.star.doc}; scorecard measured at "
        f"{scorecard.measured_at if scorecard else '-'} in {target.checkout}",
        f"  {'row':<28} {'value':>12} {'last week':>12} {'change':>9} {'target':>10}  status",
    ]
    for change in review.changes:
        row = change.row
        previous = _cell(change.previous) if change.has_previous else "-"
        lines.append(
            f"  {row.row:<28} {_cell(row.value):>12} {previous:>12} {change.change:>9} "
            f"{_cell(row.target):>10}  {row.status}"
        )
    lines.append(
        f"  {len(review.pulls)} PR(s) merged to {target.star.branch} since "
        f"{review.since.date().isoformat()}:"
    )
    lines += [_pull(item) for item in review.pulls if not item.unmatched]
    unmatched = [_pull(item) for item in review.pulls if item.unmatched]
    if unmatched:
        lines.append(
            f"  {len(unmatched)} of them carry a North star line that matches no scorecard row:"
        )
        lines += unmatched
    lines += [f"  FLAG: {flag}" for flag in review.flags]
    lines.append(
        f"  Verdict: north_star_review.py record {review.repo} reviewed --note \"<one line>\""
    )
    return lines


def render_review(review: RepoReview) -> list[str]:
    if review.status == NOT_DUE:
        return [f"{review.repo}: not due ({_last(review)})"]
    if review.status == NOT_CONFIGURED:
        return [
            f"{review.repo}: due ({_last(review)}) but NOT CONFIGURED — {review.reason}; "
            "nothing was measured, so no review is shown."
        ]
    if review.status == UNREADABLE:
        return [f"{review.repo}: due ({_last(review)}) but COULD NOT READ — {review.reason}"]
    return _measured(review)


def render_sweep(result: SweepResult) -> str:
    if not result.reviews:
        return NONE_DECLARED + "\n"
    lines = [headline(result)]
    for review in result.reviews:
        lines += render_review(review)
    return "\n".join(lines) + "\n"


def render_record(row: dict[str, Any]) -> str:
    return (
        f"Recorded {row['repo']} as reviewed at {row['at']} with {len(row['values'])} "
        f"scorecard value(s) from run {row['measured_run']}: {row['note']}"
    )
