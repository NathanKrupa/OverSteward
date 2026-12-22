# ABOUTME: MIDDLE service for Sentry triage — the verdict ledger, the sweep diff, and the record step.
# ABOUTME: Steady state is inbox zero on Sentry *issues*: every one fixed, filed, or resolved-with-reason.

"""Deterministic Sentry triage (OS#338).

Sentry-native email alerts are Layer 0 — they tell you something happened. This
module is the pull side: it answers *what has not been ruled on yet*, and
remembers every ruling so the answer drains instead of repeating.

**Why a verdict ledger.** "Unresolved in Sentry" is not the same question as
"unread by us". An issue that has been filed as a repo issue is still unresolved
in Sentry — correctly so, since the bug is still there — but it is no longer
untriaged. Subtracting recorded verdicts is what turns a permanently-red list
into a queue that reaches zero, and what makes a future cron backstop (OS#339)
a safe no-op rather than a nightly re-notification.

**Why ``filed`` lapses.** The repo issue is what will get the bug fixed, so the
verdict holds only while that issue is open (OS#856), as in the stage-health and
ci-red sweeps. Once it closes, or if it never existed, a Sentry issue that is
still unresolved comes back for a ``fixed`` or a fresh ruling.

**Why ``fixed`` and ``noise-resolved`` lapse.** Each rules on what had happened
when it was recorded. An issue still unresolved whose last event came after that
is the error happening again, so it comes back (OS#933). An event at the very
moment of the verdict counts as after it, and so does a time that cannot be read:
nothing shows that the verdict covered it.

**Why "nothing new" and "could not look" must differ.** A sweep that could not
reach Sentry has found nothing *and knows nothing*. Rendering it like a clean
sweep converts an outage into a false all-clear — the same doctrine the
worktree doctor's ``sweep`` verb follows. The service raises
:class:`~oversteward.sentry.client.SentryUnavailableError` rather than returning
an empty result, so the two can never share an exit path. A filed issue whose
state GitHub would not give raises
:class:`~oversteward.stage_health.sources.IssueStateUnavailableError` the same way.

There are no LLM calls here, by design: this decides what is *unread*, never
what the fix should be.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from oversteward.stage_health.sources import STATE_MISSING, IssueStateUnavailableError
from oversteward.stage_health.triage import REF_REPOS, STATE_CLOSED, STATE_OPEN

from .client import SentryUnavailableError
from .intake import Intake, judge, unwatched
from .models import Outcomes, SentryIssue, SentryMonitor, SentryProject

VERDICT_FILED = "filed"
#: The three ways an issue leaves the queue. There is no "later", because
#: "later" is how an inbox stops being zero.
VERDICTS: tuple[str, ...] = ("fixed", VERDICT_FILED, "noise-resolved")

#: The issue a ref opens with, ``GS#12`` or ``owner/name#12``. Refs carry a note
#: after it ("GS#12 — the slow query"), and only the first issue is read.
_REF = re.compile(
    r"\s*(?P<written>(?:(?P<full>[\w.-]+/[\w.-]+)|(?P<prefix>[A-Z]+))#(?P<number>[1-9][0-9]*))\b"
)

#: On-disk keys, shared by the ledger and the pending snapshot. Sentry's own
#: camelCase spelling is kept so a line reads the same as the API response it
#: came from.
KEY_SHORT_ID = "shortId"
KEY_ID = "id"
KEY_PROJECT = "project"
KEY_TITLE = "title"
KEY_FIRST_SEEN = "firstSeen"
KEY_LAST_SEEN = "lastSeen"


#: ``(repo, number) -> "open" | "closed" | "missing"``.
IssueStates = Callable[[str, int], str]


class TriageError(RuntimeError):
    """Raised when a verdict cannot be recorded as asked."""


class IssueSource(Protocol):
    """The slice of the Sentry connector the sweep depends on."""

    def list_projects(self) -> Sequence[SentryProject]: ...

    def list_unresolved_issues(self, project_slug: str) -> Sequence[SentryIssue]: ...

    def list_monitors(self) -> Sequence[SentryMonitor]: ...

    def read_outcomes(self, project_id: str = "") -> Outcomes: ...


@dataclass(frozen=True)
class LedgerEntry:
    """One recorded ruling. Keyed by ``short_id``; a later line supersedes an earlier one."""

    short_id: str
    issue_id: str
    project: str
    title: str
    first_seen: str
    verdict: str
    ref: str
    recorded_at: str

    def to_dict(self) -> dict:
        return {
            KEY_SHORT_ID: self.short_id,
            KEY_ID: self.issue_id,
            KEY_PROJECT: self.project,
            KEY_TITLE: self.title,
            KEY_FIRST_SEEN: self.first_seen,
            "verdict": self.verdict,
            "ref": self.ref,
            "recordedAt": self.recorded_at,
        }


@dataclass(frozen=True)
class SweepResult:
    """What one sweep saw. ``new_issues`` is the queue; the counts are the context."""

    projects: tuple[str, ...]
    new_issues: tuple[SentryIssue, ...]
    unresolved_count: int
    recorded_count: int
    #: Why each queued issue already ruled on is back, by short id.
    lapsed: Mapping[str, str]
    #: Whether Sentry took in what was sent to it; empty when that could not be read.
    intake: tuple[Intake, ...]
    #: Why the intake could not be read, or ``""``.
    intake_error: str
    #: The disabled cron monitors: jobs whose check-ins Sentry will not take.
    unwatched: tuple[SentryMonitor, ...]
    #: Why the monitors could not be read, or ``""``.
    monitors_error: str

    @property
    def is_blind(self) -> bool:
        """Whether Sentry refused something this sweep cannot explain, or could not be asked."""
        unread = self.intake_error or self.monitors_error
        return bool(unread) or any(intake.is_blind for intake in self.intake)

    @property
    def is_current(self) -> bool:
        return not self.new_issues


@dataclass(frozen=True)
class TriageStore:
    """The two files triage keeps: the durable ledger, and the last sweep's queue.

    The pending snapshot exists so ``record`` needs no network. An issue ruled
    ``fixed`` is resolved in Sentry first, which removes it from the unresolved
    list — so re-fetching its metadata at record time would fail exactly when it
    matters most.
    """

    ledger_path: Path
    pending_path: Path

    def recorded(self) -> dict[str, LedgerEntry]:
        """Every ruling so far, keyed by short id. A damaged line is skipped, not fatal."""
        entries: dict[str, LedgerEntry] = {}
        try:
            text = self.ledger_path.read_text(encoding="utf-8")
        except OSError:
            return entries
        for line in text.splitlines():
            entry = _entry_from_line(line)
            if entry is not None:
                entries[entry.short_id] = entry
        return entries

    def append(self, entry: LedgerEntry) -> None:
        """Append one ruling. The ledger is append-only; the last line for a key wins."""
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        with self.ledger_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry.to_dict(), sort_keys=True) + "\n")

    def pending(self) -> dict[str, SentryIssue]:
        """The last sweep's untriaged issues, keyed by short id."""
        try:
            rows = json.loads(self.pending_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(rows, list):
            return {}
        issues = [_issue_from_row(row) for row in rows]
        return {issue.short_id: issue for issue in issues if issue.short_id}

    def save_pending(self, issues: Iterable[SentryIssue]) -> None:
        """Replace the pending snapshot. Only ever called after a sweep that succeeded."""
        rows = [_row_for_issue(issue) for issue in issues]
        self.pending_path.parent.mkdir(parents=True, exist_ok=True)
        self.pending_path.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")


def _row_for_issue(issue: SentryIssue) -> dict:
    return {
        KEY_ID: issue.id,
        KEY_SHORT_ID: issue.short_id,
        KEY_PROJECT: issue.project,
        KEY_TITLE: issue.title,
        KEY_FIRST_SEEN: issue.first_seen,
        "permalink": issue.permalink,
        "count": issue.count,
        KEY_LAST_SEEN: issue.last_seen,
    }


def _issue_from_row(row: dict) -> SentryIssue:
    return SentryIssue(
        id=str(row.get(KEY_ID, "")),
        short_id=str(row.get(KEY_SHORT_ID, "")),
        project=str(row.get(KEY_PROJECT, "")),
        title=str(row.get(KEY_TITLE, "")),
        first_seen=str(row.get(KEY_FIRST_SEEN, "")),
        permalink=str(row.get("permalink", "")),
        count=int(row.get("count") or 0),
        last_seen=str(row.get(KEY_LAST_SEEN) or ""),
    )


def _entry_from_line(line: str) -> LedgerEntry | None:
    """One ledger line, or None if it is blank or damaged."""
    if not line.strip():
        return None
    try:
        payload = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict) or not payload.get(KEY_SHORT_ID):
        return None
    return LedgerEntry(
        short_id=str(payload.get(KEY_SHORT_ID, "")),
        issue_id=str(payload.get(KEY_ID, "")),
        project=str(payload.get(KEY_PROJECT, "")),
        title=str(payload.get(KEY_TITLE, "")),
        first_seen=str(payload.get(KEY_FIRST_SEEN, "")),
        verdict=str(payload.get("verdict", "")),
        ref=str(payload.get("ref", "")),
        recorded_at=str(payload.get("recordedAt", "")),
    )


def sweep(source: IssueSource, store: TriageStore, issue_states: IssueStates) -> SweepResult:
    """Unresolved issues across every project, minus the ones already ruled on.

    A ``filed`` verdict counts only while the issue it names is open, and only the
    refs of issues still unresolved in Sentry are read, each once. Any other verdict
    counts only while the error has not been seen since it was recorded.

    Raises rather than returning an empty result when Sentry, or the state of an
    issue a verdict names, cannot be read — see the module docstring on why the
    two outcomes must never converge. Events Sentry refused, or a refusal count
    or monitor list that cannot be read, are carried in the result instead: the queue
    was read and is still worth ruling on, but it is not the whole answer.
    """
    ruled = store.recorded()
    projects = list(source.list_projects())
    issues: list[SentryIssue] = []
    for project in projects:
        issues.extend(source.list_unresolved_issues(project.slug))
    read_once = lru_cache(maxsize=None)(issue_states)
    lapsed = {
        issue.short_id: reason
        for issue in issues
        if issue.short_id in ruled
        and (reason := _lapse_reason(ruled[issue.short_id], issue.last_seen, read_once))
    }
    disabled, monitors_error = _read_unwatched(source)
    intake, intake_error = _read_intake(source, disabled)
    new = tuple(i for i in issues if i.short_id not in ruled or i.short_id in lapsed)
    return SweepResult(
        projects=tuple(project.slug for project in projects),
        new_issues=new,
        unresolved_count=len(issues),
        recorded_count=len(ruled),
        lapsed=lapsed,
        intake=intake,
        intake_error=intake_error,
        unwatched=disabled,
        monitors_error=monitors_error,
    )


def _read_unwatched(source: IssueSource) -> tuple[tuple[SentryMonitor, ...], str]:
    """``(the disabled monitors, why they could not be read)``."""
    try:
        return unwatched(source.list_monitors()), ""
    except SentryUnavailableError as exc:
        return (), str(exc)


def _read_intake(
    source: IssueSource, disabled: Iterable[SentryMonitor]
) -> tuple[tuple[Intake, ...], str]:
    """``(the intake, why it could not be read)``; one of the two is always empty."""
    try:
        explained = [source.read_outcomes(p) for p in sorted({m.project_id for m in disabled})]
        return judge(source.read_outcomes(), explained), ""
    except SentryUnavailableError as exc:
        return (), str(exc)


def filed_issue(ref: str) -> tuple[str, int, str] | None:
    """``(repo, number, as written)`` for the issue ``ref`` opens with; None when it names none."""
    match = _REF.match(ref)
    if match is None:
        return None
    repo = match["full"] or REF_REPOS.get(match["prefix"])
    return (repo, int(match["number"]), match["written"]) if repo else None


def _lapse_reason(entry: LedgerEntry, last_seen: str, issue_states: IssueStates) -> str:
    """Why ``entry`` no longer keeps its issue out of the queue, or ``""`` while it does."""
    if entry.verdict == VERDICT_FILED:
        return _filed_lapse(entry, issue_states)
    return _seen_since(entry, last_seen)


def _seen_since(entry: LedgerEntry, last_seen: str) -> str:
    """Why an error ruled ``fixed`` or ``noise-resolved`` counts as seen since, or ``""``."""
    ruled = f"ruled {entry.verdict} → {entry.ref}" if entry.ref else f"ruled {entry.verdict} with no ref"
    seen, recorded = _instant(last_seen), _instant(entry.recorded_at)
    if seen is None:
        return f"{ruled}, and its last-seen time cannot be read: {last_seen!r}"
    if recorded is None:
        return f"{ruled}, and the verdict's own time cannot be read: {entry.recorded_at!r}"
    if seen < recorded:
        return ""
    return f"{ruled} at {entry.recorded_at}, and last seen {last_seen}"


def _instant(text: str) -> datetime | None:
    """The instant an ISO 8601 time names; None when unreadable or without a zone."""
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def _filed_lapse(entry: LedgerEntry, issue_states: IssueStates) -> str:
    """Why the issue a ``filed`` verdict names no longer holds it, or ``""`` while it does."""
    issue = filed_issue(entry.ref)
    if issue is None:
        return f"ruled filed with a ref that names no issue: {entry.ref!r}"
    repo, number, written = issue
    state = issue_states(repo, number)
    if state == STATE_OPEN:
        return ""
    if state == STATE_CLOSED:
        return f"ruled filed → {written}, and {written} is closed"
    if state == STATE_MISSING:
        return f"ruled filed → {written}, and {written} does not exist"
    raise IssueStateUnavailableError(f"{repo}#{number}: unexpected issue state {state!r}")


def record(
    store: TriageStore,
    short_id: str,
    verdict: str,
    ref: str,
    when: datetime,
) -> LedgerEntry:
    """Rule on one issue. The next sweep leaves it out until the verdict lapses.

    The issue's metadata comes from the pending snapshot rather than a fresh
    fetch, so a verdict can still be recorded after the issue was resolved in
    Sentry. The clock is a parameter: nothing here reads it.
    """
    if verdict not in VERDICTS:
        raise TriageError(f"unknown verdict {verdict!r} — expected one of {', '.join(VERDICTS)}")
    issue = store.pending().get(short_id)
    if issue is None:
        raise TriageError(
            f"{short_id} is not in the last sweep's queue — run `sentry_triage.py sweep` first, "
            "or check the short id."
        )
    entry = _ruling(issue, verdict, ref, when)
    store.append(entry)
    return entry


def _ruling(issue: SentryIssue, verdict: str, ref: str, when: datetime) -> LedgerEntry:
    """The ledger line for one ruling — the issue's identity plus the verdict."""
    return LedgerEntry(
        short_id=issue.short_id,
        issue_id=issue.id,
        project=issue.project,
        title=issue.title,
        first_seen=issue.first_seen,
        verdict=verdict,
        ref=ref,
        recorded_at=when.isoformat(),
    )
