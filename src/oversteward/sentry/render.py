# ABOUTME: Text rendering for the Sentry triage sweep and record steps — formatting only.
# ABOUTME: The clean-sweep line is deliberately unlike any failure line; see triage.py's docstring.

from __future__ import annotations

from .intake import Intake
from .triage import VERDICT_FILED, LedgerEntry, SweepResult, filed_issue

#: The one line a drained ledger prints. It must never be reachable from a
#: failed read — "I found nothing" and "I could not look" are different answers.
LEDGER_CURRENT = "Sentry ledger current — nothing to triage."
#: The empty queue of a sweep that was blind to some errors.
EMPTY_BUT_BLIND = "No stored issue awaits a verdict, but this is not a clean sweep: see above."


def render_sweep(result: SweepResult) -> str:
    """The sweep report: what Sentry took in, then the clean line or the queue with its context."""
    head = [*_unread_lines(result), *_intake_lines(result), *_unwatched_lines(result)]
    return "".join(f"{line}\n" for line in head) + "\n" + _render_queue(result)


def _unread_lines(result: SweepResult) -> list[str]:
    lines = []
    if result.intake_error:
        lines += [
            f"COULD NOT LOOK at what Sentry refused — {result.intake_error}",
            "An error it refused is not in this queue.",
        ]
    if result.monitors_error:
        lines.append(f"COULD NOT LOOK at which cron monitors are disabled — {result.monitors_error}")
    return lines


def _unwatched_lines(result: SweepResult) -> list[str]:
    if not result.unwatched:
        return []
    names = ", ".join(f"{monitor.project}/{monitor.slug}" for monitor in result.unwatched)
    return [
        f"UNWATCHED: {len(result.unwatched)} cron monitor(s) are disabled in Sentry, "
        f"so it will not say when these jobs stop: {names}."
    ]


def _intake_lines(result: SweepResult) -> list[str]:
    worst_first = sorted(result.intake, key=lambda i: (not i.is_blind, not i.last_refused))
    return [_intake_line(intake) + _explained(intake) for intake in worst_first]


def _explained(intake: Intake) -> str:
    if not intake.explained:
        return ""
    return f" Not counted: {intake.explained:,} refused in a project with a disabled monitor."


def _intake_line(intake: Intake) -> str:
    if not intake.last_refused:
        accepted = f"last accepted {intake.last_accepted}, " if intake.last_accepted else "none accepted and "
        return f"Sentry {intake.noun}: {accepted}none refused since {intake.since}."
    counts = ", ".join(f"{count:,} {reason}" for reason, count in intake.refused.items())
    refused = f"{sum(intake.refused.values()):,} refused"
    if intake.refusing:
        accepted = f"last accepted {intake.last_accepted}" if intake.last_accepted else (
            f"none accepted since at least {intake.since}"
        )
        return (
            f"Sentry is REFUSING {intake.noun}: {accepted}, {refused} since ({counts}). "
            "What it refuses is not in this queue."
        )
    span = f"{refused} from {intake.first_refused} to {intake.last_refused} ({counts})"
    if intake.partial:
        return (
            f"Sentry REFUSED some {intake.noun}: {span}, last accepted {intake.last_accepted}. "
            "What it refused is not in this queue."
        )
    return f"Sentry {intake.noun}: {span}, and accepting again. What it refused is not in this queue."


def _render_queue(result: SweepResult) -> str:
    scope = f"{result.unresolved_count} unresolved across {len(result.projects)} project(s)"
    if result.is_current:
        verdict = EMPTY_BUT_BLIND if result.is_blind else LEDGER_CURRENT
        return f"{verdict}\n{scope}; {result.recorded_count} ruled on.\n"
    back = f", {len(result.lapsed)} of them back in the queue" if result.lapsed else ""
    lines = [
        f"{len(result.new_issues)} Sentry issue(s) awaiting a verdict "
        f"({scope}; {result.recorded_count} ruled on{back}).",
        "",
    ]
    lines.extend(
        _render_issue(index, issue, result.lapsed.get(issue.short_id, ""))
        for index, issue in enumerate(result.new_issues, 1)
    )
    lines.append("")
    lines.append("Verdict for each: fixed | filed | noise-resolved")
    return "\n".join(lines) + "\n"


def _render_issue(index: int, issue, lapsed: str) -> str:
    head = f"{index:>3}. {issue.short_id}  [{issue.project}]  {issue.title}"
    detail = (
        f"     first seen {issue.first_seen or 'unknown'}"
        f" · last seen {issue.last_seen or 'unknown'} · {issue.count} event(s)"
    )
    if issue.permalink:
        detail += f" · {issue.permalink}"
    if lapsed:
        detail += f"\n     back in the queue: {lapsed}"
    return f"{head}\n{detail}"


def render_record(entry: LedgerEntry) -> str:
    """Confirmation of one recorded verdict."""
    ref = f" → {entry.ref}" if entry.ref else ""
    line = f"Recorded {entry.short_id} as {entry.verdict}{ref} (at {entry.recorded_at})."
    if entry.verdict == VERDICT_FILED and filed_issue(entry.ref) is None:
        line += (
            "\nThis ref names no issue (GS#12, or owner/name#12), so the next sweep offers it again."
        )
    return line
