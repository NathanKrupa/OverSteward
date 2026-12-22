# ABOUTME: Text rendering for the Sentry triage sweep and record steps — formatting only.
# ABOUTME: The clean-sweep line is deliberately unlike any failure line; see triage.py's docstring.

from __future__ import annotations

from .triage import VERDICT_FILED, LedgerEntry, SweepResult, filed_issue

#: The one line a drained ledger prints. It must never be reachable from a
#: failed read — "I found nothing" and "I could not look" are different answers.
LEDGER_CURRENT = "Sentry ledger current — nothing to triage."


def render_sweep(result: SweepResult) -> str:
    """The sweep report: either the clean line, or the queue with its context."""
    scope = f"{result.unresolved_count} unresolved across {len(result.projects)} project(s)"
    if result.is_current:
        return f"{LEDGER_CURRENT}\n{scope}; {result.recorded_count} ruled on.\n"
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
