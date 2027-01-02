# ABOUTME: MIDDLE service for the Estate Brief — decides what shipped, the one ask, and what is URGENT.
# ABOUTME: Renders a short plain-markdown note a vault-only skill reads aloud; it never writes a file.

"""Compose the nightly Estate Brief.

The brief is read aloud at the morning check-in by a skill that can only read
vault files, so it says four things and nothing else:

* **URGENT** — a Railway service that is down or in a state nothing
  classifies, or a liveness sweep that could not look. Rendered only when
  there is something to say. A service whose failure is already filed is
  marked ``KNOWN→<repo>#n`` — only through an exact ``<context>/<service>`` key
  recorded in ``data/known_failures.yaml``, only while that issue is open, and,
  when the entry carries a ``signature``, only when the crash's final log line
  contains it; never by matching titles. An unsignatured entry says so on its
  line. Sentry is not read yet.
* **Shipped** — pull requests *merged* in the window, grouped by repository,
  with a count. A pull request closed without merging never counts, and
  ``0 shipped`` is a measured answer, not a missing one.
* **The one ask** — at most one ``needs-input`` issue: the oldest open one,
  with its latest ``@nathankrupa question:`` comment (else its body), trimmed,
  so the check-in can put the question word for word. With no ask waiting, the
  longest-idle Incubator candidate from the sweep is offered instead. Every
  other ask stays out of the note by design.
* **Shelved overnight** — what the latest completed abandoned-work sweep run
  in the window decided, from its ledger. A dry-run line renders as "would …",
  never as a thing done. The run must also be fresh when ``sweep_max_age`` is
  given (the nightly unit gives it, because its sweep runs moments before the
  brief): otherwise yesterday's run would stand in for tonight's failed one.
  With no such run the note says so rather than "nothing shelved", and lists
  only what a run that did not finish recorded after the last completed one.

GitHub failures propagate: a brief missing a repository is a smaller estate
than exists. A liveness sweep that could not look, or had nothing configured to
look at, does not stop the brief — the note still ships, naming the gap under
URGENT — but the brief records which of the two it was, so the caller can give
each its own exit code.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

from oversteward.board.client import read_estate
from oversteward.board.config import RepoRef
from oversteward.board.models import Issue
from oversteward.brief.client import (
    AskThread,
    PullRequest,
    RepoActivity,
    read_activity,
    read_thread,
)
from oversteward.liveness.check import ProjectRef, crash_line, sweep
from oversteward.liveness.client import RailwayConfigError, RailwayUnavailableError
from oversteward.liveness.models import LivenessReport, ServiceState
from oversteward.shelve.ledger import MODE_APPLIED, LedgerEntry
from oversteward.shelve.sweep import (
    RULE_BRANCH,
    RULE_INCUBATOR,
    RULE_PR_DEPENDABOT,
    RULE_PR_UNJUDGED,
    RULE_RUN,
    RULE_WORKTREE,
    VERB_FAILED,
    VERB_REPORT,
    WRITE_VERBS,
    said,
)

#: Merged pull requests listed per repository before the rest collapse to ``+N more``.
SHIPPED_PER_REPO = 3
#: Shelving lines listed before the rest collapse to ``+N more``.
SHELVED_LISTED = 5
#: The comment prefix a dispatched agent asks Nathan with (``/answer`` reads the same).
QUESTION_MARKER = "@nathankrupa question:"
#: Characters of the question kept under the ask's link.
QUESTION_CHARS = 600

_KNOWN_ISSUE = re.compile(r"^([a-z0-9][a-z0-9-]*)#(\d+)$")
_KNOWN_KEY = re.compile(r"^([a-z0-9][a-z0-9-]*)/(\S+)$")

ActivityReader = Callable[[RepoRef, datetime], RepoActivity]
UrgentReader = Callable[[], Sequence[str]]
ThreadReader = Callable[[RepoRef, int], AskThread]
ShelvedReader = Callable[[], Sequence[LedgerEntry]]


class UrgentRead(Enum):
    """How the URGENT source answered. The two failures must never print the same."""

    MEASURED = "measured"
    #: The sweep ran and could not look: Railway unreachable or unreadable.
    BLIND = "blind"
    #: Nothing was configured to look at: no context carries a ``railway:`` block.
    UNCONFIGURED = "unconfigured"


class ShelvedRead(Enum):
    """How the sweep ledger answered. Each prints differently."""

    MEASURED = "measured"
    #: The ledger holds no completed sweep run inside the window.
    NO_RUN = "no-run"
    #: The ledger exists and could not be read or parsed.
    UNREADABLE = "unreadable"
    #: No ledger path was given.
    UNCONFIGURED = "unconfigured"


@dataclass(frozen=True, slots=True)
class Shelved:
    read: ShelvedRead
    #: Window entries, latest per item, run lines excluded.
    entries: tuple[LedgerEntry, ...] = ()
    detail: str = ""


@dataclass(frozen=True, slots=True)
class KnownIssue:
    """A recorded issue for one failing service: registry id, issue number, and failure.

    ``signature`` is a literal substring of the crash's final log line that
    names *this* failure; ``None`` means the entry is unsignatured, so any
    crash of the service reads as this issue.
    """

    repo: str
    number: int
    signature: str | None = None

    def __str__(self) -> str:
        return f"{self.repo}#{self.number}"


_SIGNED_KEYS = frozenset({"issue", "signature"})


def _issue_and_signature(value: Any) -> tuple[str, str | None] | None:
    """Split an entry's value into its issue text and signature; ``None`` when malformed."""
    if not isinstance(value, Mapping):
        return str(value), None
    signature = value.get("signature")
    if set(value) != _SIGNED_KEYS or not isinstance(signature, str) or not signature.strip():
        return None
    return str(value["issue"]), signature


def known_failures(data: Mapping[str, Any], repos: Sequence[RepoRef]) -> dict[str, KnownIssue]:
    """The ``railway:`` map of ``data/known_failures.yaml``, validated.

    Keys are ``<registry context id>/<service name>`` exactly as the liveness
    sweep names them. A value is ``<registry id>#<issue>`` (unsignatured), or a
    mapping of exactly ``issue`` and a non-blank ``signature`` — a blank one is
    a substring of every line, so it would mute any crash. Both registry ids
    must be contexts with a GitHub remote, and the service name must be one
    whitespace-free token; anything else is a ``ValueError``. Whether the
    service exists on Railway is not checked here: a key naming a service that
    does not exist never matches, so it fails toward the alarm, never a mute.
    Lookup is an exact dictionary match — never a pattern or a title.
    """
    ids = {repo.id for repo in repos}
    found: dict[str, KnownIssue] = {}
    for key, value in (data.get("railway") or {}).items():
        parts = _issue_and_signature(value)
        match = _KNOWN_ISSUE.match(parts[0]) if parts is not None else None
        named = _KNOWN_KEY.match(str(key))
        if named is None or named[1] not in ids or match is None or match[1] not in ids:
            raise ValueError(
                f"known_failures: {key!r}: {value!r} is not <context>/<service>: <repo>#<n> "
                "or {issue: <repo>#<n>, signature: <non-blank text>}"
            )
        found[str(key)] = KnownIssue(match[1], int(match[2]), parts[1])
    return found


@dataclass(frozen=True, slots=True)
class Brief:
    generated_at: datetime
    window: timedelta
    #: ``(repo id, merged pull requests)`` for each repository that shipped, in registry order.
    shipped: tuple[tuple[str, tuple[PullRequest, ...]], ...]
    ask: Issue | None
    urgent: tuple[str, ...]
    #: Whether the URGENT lines are a measurement; when not, they name the gap.
    urgent_read: UrgentRead
    #: The ask's question, trimmed; ``None`` when there is no ask.
    question: str | None = None
    shelved: Shelved = Shelved(ShelvedRead.UNCONFIGURED)

    @property
    def shipped_count(self) -> int:
        return sum(len(pulls) for _, pulls in self.shipped)


FinalLineReader = Callable[[ProjectRef, ServiceState], str]


def _signature_miss(issue: KnownIssue, read_line: Callable[[], str]) -> str | None:
    """Why a signed entry does not cover this crash, or ``None`` when it does (or is unsigned).

    A literal, case-sensitive substring test on the crash's final log line. A
    line that cannot be read is a miss, so it alarms rather than mutes.
    """
    if issue.signature is None:
        return None
    try:
        line = read_line()
    except RailwayUnavailableError as exc:
        return f"known service, crash not read — {exc}; recorded issue {issue}"
    if issue.signature in line:
        return None
    return f"known service, different failure — recorded issue {issue} is signed {issue.signature!r}"


def _urgent_line(
    state: ServiceState,
    issue: KnownIssue | None,
    is_open: Callable[[KnownIssue], bool],
    read_line: Callable[[], str],
) -> str:
    newer = state.overriding
    status = (newer.status if newer else state.status) or "in an unknown state"
    line = f"Railway: {state.project} / {state.name} is {status}"
    if newer is not None:
        line += " (a new deployment; the previous one still serves)"
    if issue is None:
        return line
    miss = _signature_miss(issue, read_line)
    if miss is not None:
        return f"{line} ({miss})"
    if not is_open(issue):
        return f"{line} (recorded issue {issue} is no longer open)"
    gap = " (unsignatured: any crash reads as this issue)" if issue.signature is None else ""
    return f"KNOWN→{issue}{gap} — {line}"


def liveness_urgent(
    projects: Sequence[ProjectRef],
    *,
    sweeper: Callable[[Sequence[ProjectRef]], LivenessReport] = sweep,
    known: Mapping[str, KnownIssue] | None = None,
    is_open: Callable[[KnownIssue], bool] = lambda _issue: False,
    final_line: FinalLineReader = crash_line,
) -> tuple[str, ...]:
    """One line per Railway service that is down or in a state nothing classifies,
    then one per cron that did not start when it was last due, then one per declared
    heartbeat that is missing, absent, stale, unreadable or blind.

    A service whose exact ``<project>/<service>`` key is in ``known`` is marked
    ``KNOWN→<repo>#n`` only while that issue is open and, for a signed entry,
    only when the signature is in the crash's final log line (read only for a
    signed entry). A crash the signature misses alarms as a different failure
    of a known service; an unsignatured entry is marked KNOWN but says so; a
    recorded issue that has closed leaves the line a fresh alarm, saying so.
    """
    known = known or {}
    by_name = {project.name: project for project in projects}
    report = sweeper(projects)
    services = tuple(
        _urgent_line(
            state,
            known.get(f"{state.project}/{state.name}"),
            is_open,
            lambda state=state: final_line(by_name[state.project], state),
        )
        for state in report.findings
    )
    crons = tuple(
        f"Railway: {c.project} / {c.service} cron did not fire ({c.detail})"
        for c in report.cron_findings
    )
    beats = tuple(
        f"Railway: {b.project} / {b.service} heartbeat {b.problem} ({b.detail})"
        for b in report.heartbeat_findings
    )
    return services + crons + beats


def question_text(thread: AskThread) -> str:
    """The latest ``@nathankrupa question:`` comment's text, else the body; trimmed."""
    asked = [c for c in thread.comments if QUESTION_MARKER in c.lower()]
    if asked:
        latest = asked[-1]
        text = latest[latest.lower().index(QUESTION_MARKER) + len(QUESTION_MARKER):]
        # The marker is often bolded (``**@nathankrupa question:**``); drop the closing emphasis.
        text = text.lstrip("*_ \t\n")
    else:
        text = thread.body
    text = " ".join(text.split())
    if len(text) > QUESTION_CHARS:
        text = text[: QUESTION_CHARS - 1].rstrip() + "…"
    return text


def _shelved(
    read_shelved: ShelvedReader | None,
    since: datetime,
    now: datetime,
    max_age: timedelta | None,
) -> Shelved:
    """The latest completed run's entries, or why there is none.

    Every line a run writes carries the run's one start time, so a run's entries
    are exactly the lines stamped with its closing line's time.
    """
    if read_shelved is None:
        return Shelved(ShelvedRead.UNCONFIGURED)
    try:
        entries = read_shelved()
    except FileNotFoundError as exc:
        return Shelved(ShelvedRead.NO_RUN, detail=f"no ledger at {exc.filename}")
    except (OSError, ValueError) as exc:
        return Shelved(ShelvedRead.UNREADABLE, detail=str(exc))
    window = [e for e in entries if since <= e.at <= now]
    runs = [e for e in window if e.rule == RULE_RUN]
    latest = max(runs, key=lambda e: e.at) if runs else None
    after = latest.at if latest is not None else since
    # Lines newer than the last closing line belong to a run that did not finish.
    unfinished = tuple(e for e in window if e.rule != RULE_RUN and e.at > after)
    fresh = latest is not None and (max_age is None or now - latest.at <= max_age)
    if fresh and not unfinished:
        ran = tuple(e for e in window if e.at == latest.at and e.rule != RULE_RUN)
        return Shelved(ShelvedRead.MEASURED, ran)
    detail = f"latest completed run {latest.at:%Y-%m-%d %H:%M}" if latest is not None else ""
    return Shelved(ShelvedRead.NO_RUN, unfinished, detail)


def _merged_in_window(pulls: Sequence[PullRequest], since: datetime) -> tuple[PullRequest, ...]:
    shipped = [p for p in pulls if p.merged_at is not None and p.merged_at >= since]
    return tuple(sorted(shipped, key=lambda p: p.merged_at))


def _oldest_ask(activity: Sequence[RepoActivity]) -> Issue | None:
    asks = [issue for repo in activity for issue in repo.asks]
    if not asks:
        return None
    return min(asks, key=lambda issue: (issue.created_at, issue.repo, issue.number))


def _read_urgent(read_urgent: UrgentReader) -> tuple[tuple[str, ...], UrgentRead]:
    try:
        return tuple(read_urgent()), UrgentRead.MEASURED
    except RailwayConfigError as exc:
        return (f"Railway liveness is not configured — {exc}",), UrgentRead.UNCONFIGURED
    except RailwayUnavailableError as exc:
        return (f"Could not check Railway — {exc}",), UrgentRead.BLIND


def _question(ask: Issue | None, repos: Sequence[RepoRef], read: ThreadReader) -> str | None:
    if ask is None:
        return None
    repo = next(r for r in repos if r.id == ask.repo)
    return question_text(read(repo, ask.number))


def compose(
    repos: Sequence[RepoRef],
    *,
    now: datetime,
    window: timedelta,
    read_urgent: UrgentReader,
    read: ActivityReader = read_activity,
    read_thread: ThreadReader = read_thread,
    read_shelved: ShelvedReader | None = None,
    sweep_max_age: timedelta | None = None,
) -> Brief:
    """Read every repository and decide what the brief says."""
    since = now - window
    by_repo = read_estate(repos, reader=lambda repo: read(repo, since))
    activity = list(by_repo.values())
    shipped = tuple(
        (repo_id, merged)
        for repo_id, merged in ((a.repo, _merged_in_window(a.pulls, since)) for a in activity)
        if merged
    )
    urgent, urgent_read = _read_urgent(read_urgent)
    ask = _oldest_ask(activity)
    return Brief(
        generated_at=now,
        window=window,
        shipped=shipped,
        ask=ask,
        urgent=urgent,
        urgent_read=urgent_read,
        question=_question(ask, repos, read_thread),
        shelved=_shelved(read_shelved, since, now, sweep_max_age),
    )


def _window_phrase(window: timedelta) -> str:
    hours = int(window.total_seconds() // 3600)
    return "the last 24 hours" if hours == 24 else f"the last {hours} hours"


def _shipped_lines(brief: Brief) -> list[str]:
    count = brief.shipped_count
    repos = len(brief.shipped)
    where = f" across {repos} repo{'s' if repos != 1 else ''}" if count else ""
    lines = ["## Shipped", "", f"{count} shipped{where} in {_window_phrase(brief.window)}."]
    for repo_id, pulls in brief.shipped:
        lines += ["", f"**{repo_id}** ({len(pulls)})"]
        lines.extend(f"- {p.title} (#{p.number})" for p in pulls[:SHIPPED_PER_REPO])
        if len(pulls) > SHIPPED_PER_REPO:
            lines.append(f"- +{len(pulls) - SHIPPED_PER_REPO} more")
    return lines


def _incubator_candidate(shelved: Shelved) -> LedgerEntry | None:
    candidates = [e for e in shelved.entries if e.rule == RULE_INCUBATOR]
    if not candidates:
        return None
    return max(candidates, key=lambda e: (e.idle_days or 0, e.repo, -(e.number or 0)))


def _ask_lines(brief: Brief) -> list[str]:
    lines = ["## The one ask", ""]
    if brief.ask is not None:
        ask = brief.ask
        lines.append(f"[{ask.title}]({ask.url}) — {ask.repo} #{ask.number}")
        if brief.question:
            lines += ["", f"> {brief.question}"]
        return lines
    candidate = _incubator_candidate(brief.shelved)
    if candidate is None:
        lines.append("Nothing is waiting on you.")
    else:
        lines.append(
            f"Move to the Incubator? [{candidate.title}]({candidate.url}) — {candidate.repo} "
            f"#{candidate.number}, idle {candidate.idle_days} days."
        )
    return lines


_REPORTED = (
    (RULE_BRANCH, "branch with no pull request", "branches with no pull request"),
    (RULE_WORKTREE, "unlanded worktree", "unlanded worktrees"),
    (RULE_PR_UNJUDGED, "pull request too long to judge", "pull requests too long to judge"),
    (RULE_PR_DEPENDABOT, "Dependabot PR left open for a session to merge",
     "Dependabot PRs left open for a session to merge"),
)


def _reported_line(entries: Sequence[LedgerEntry]) -> str | None:
    counts = Counter(e.rule for e in entries if e.action == VERB_REPORT)
    parts = [
        f"{counts[rule]} {one if counts[rule] == 1 else many}"
        for rule, one, many in _REPORTED
        if counts[rule]
    ]
    return f"Reported, untouched: {', '.join(parts)}." if parts else None


def _shelved_lines(brief: Brief) -> list[str]:
    shelved = brief.shelved
    lines = ["## Shelved overnight", ""]
    if shelved.read is ShelvedRead.UNCONFIGURED:
        return lines + ["No sweep ledger configured."]
    if shelved.read is ShelvedRead.UNREADABLE:
        return lines + [f"Could not read the sweep ledger — {shelved.detail}"]
    if shelved.read is ShelvedRead.NO_RUN:
        detail = f" ({shelved.detail})" if shelved.detail else ""
        lines += [f"The abandoned-work sweep did not finish a fresh run in "
                  f"{_window_phrase(brief.window)}{detail}."]
        if shelved.entries:
            lines.append("A run that did not finish recorded:")
    writes = [e for e in shelved.entries if e.action in WRITE_VERBS]
    if writes and all(e.mode != MODE_APPLIED for e in writes):
        lines.append("Dry run — nothing below was changed on GitHub.")
    for entry in writes[:SHELVED_LISTED]:
        idle = f", idle {entry.idle_days}d" if entry.idle_days is not None else ""
        lines.append(f"- {said(entry)} {entry.repo} #{entry.number} — {entry.title}{idle}")
    if len(writes) > SHELVED_LISTED:
        lines.append(f"- +{len(writes) - SHELVED_LISTED} more")
    for entry in (e for e in shelved.entries if e.action == VERB_FAILED):
        lines.append(f"- gh failed ({entry.reason}) on {entry.repo} #{entry.number} — {entry.title}")
    if not writes and shelved.read is ShelvedRead.MEASURED:
        lines.append("Nothing shelved or reopened.")
    reported = _reported_line(shelved.entries)
    if reported:
        lines.append(reported)
    candidates = sum(1 for e in shelved.entries if e.rule == RULE_INCUBATOR)
    if candidates:
        lines.append(f"{candidates} issue{'s' if candidates != 1 else ''} idle 90+ days: Incubator candidates.")
    return lines


def render(brief: Brief) -> str:
    """The note, as plain markdown short enough to read aloud."""
    stamp = brief.generated_at
    lines = [
        "# Estate Brief",
        "",
        f"Date: {stamp:%Y-%m-%d} ({stamp:%A}), written at {stamp:%H:%M}.",
        "",
    ]
    if brief.urgent:
        lines += ["## URGENT", "", *(f"- {line}" for line in brief.urgent), ""]
    lines += _shipped_lines(brief)
    lines += ["", *_ask_lines(brief)]
    lines += ["", *_shelved_lines(brief)]
    return "\n".join(lines) + "\n"


__all__ = [
    "QUESTION_CHARS",
    "QUESTION_MARKER",
    "SHELVED_LISTED",
    "ActivityReader",
    "FinalLineReader",
    "KnownIssue",
    "Shelved",
    "ShelvedRead",
    "ShelvedReader",
    "ThreadReader",
    "UrgentRead",
    "UrgentReader",
    "SHIPPED_PER_REPO",
    "Brief",
    "compose",
    "known_failures",
    "liveness_urgent",
    "question_text",
    "render",
]
