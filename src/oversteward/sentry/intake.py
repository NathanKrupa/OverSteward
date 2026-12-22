# ABOUTME: Judges whether Sentry is taking in events — an event it refused is in no queue the sweep can read.
# ABOUTME: Pure decisions over daily outcome counts; the connector fetches them and render.py words them.

"""What Sentry refused (OS#934).

An error Sentry never stored cannot be listed as unresolved, so an empty queue
means nothing while events are being turned away. The rules, for errors and for
cron check-ins alike:

- **Refusing**: events were refused, and none has been accepted on a later day or
  the same one. Days with no traffic after the refusal do not clear it, because
  nothing in them shows that Sentry is accepting again.
- **Partly refusing**: accepted on the day of the last refusal, and on no later
  day, so the counts cannot say which came last; or refused on one of the last two
  UTC days. Two days, because "today" may be minutes old, and some of what happened
  since the last daily sweep is missing from the queue.
- **Over**: accepted on a day after the last refusal, which is itself at least a
  full day old. Worth saying, since what was refused is lost, but the queue is a
  measurement again.

The first two make the sweep "could not look".

What counts as refused was decided from what the API returned on 2026-12-22.
``rate_limited`` is Sentry turning an event away at a limit, whichever limit the
reason names, and ``abuse`` is the same at its own. ``ratelimit_backoff`` is the
SDK dropping events unsent because Sentry told it to back off, and is by far the
larger number while a quota is spent. Every other ``client_discard`` reason is
the sender's own doing (sampling, ``before_send``, a network error), and
``filtered`` and ``invalid`` judge one event, not the intake. A check-in is the
exception to the last: ``invalid`` there names a monitor Sentry will not take
check-ins for, so every run of that job goes unseen. An outcome this list does not
know counts as refused, so that a new one is reported rather than missed.

One refusal is explained rather than alarming (OS#941). Sentry turns away check-ins
sent to a **disabled** monitor as ``invalid_monitor``, and a plan with fewer monitor
seats than jobs keeps some disabled for good, so counting those would keep the sweep
red for good. It has also been seen refusing a disabled monitor's check-ins as
``over_quota``; nothing in the counts tells those from any other quota refusal, so
they count, and the sweep stays red on them. A project's ``invalid_monitor`` refusals are therefore
left out of the judgement, and counted beside it, when that project has a disabled
monitor; the sweep names the monitor as an unwatched job instead. Sentry's counts
do not name the monitor, so another monitor failing the same way in that project is
hidden by this. In a project with none disabled, nothing explains the refusal, and
it counts.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from .models import (
    CATEGORY_ERROR,
    CATEGORY_MONITOR,
    MONITOR_DISABLED,
    OutcomeRow,
    Outcomes,
    SentryMonitor,
)

#: What each category is called in the report, in the order it is reported.
NOUNS: Mapping[str, str] = {CATEGORY_ERROR: "errors", CATEGORY_MONITOR: "cron check-ins"}

ACCEPTED = "accepted"
CLIENT_DISCARD = "client_discard"
INVALID = "invalid"
BACKOFF = "ratelimit_backoff"
INVALID_MONITOR = "invalid_monitor"
NOT_REFUSED = frozenset({ACCEPTED, CLIENT_DISCARD, INVALID, "filtered"})

#: Today and yesterday, in UTC days.
RECENT_DAYS = 2


@dataclass(frozen=True)
class Intake:
    """Whether Sentry took in one category of event. Days are ``YYYY-MM-DD``, empty for never."""

    noun: str
    since: str
    last_accepted: str
    first_refused: str
    last_refused: str
    #: Refused, by reason: from the last accepted day on while ``refusing``, else in the window.
    refused: Mapping[str, int]
    refusing: bool
    partial: bool
    #: ``invalid_monitor`` refusals in projects with a disabled monitor, left out of everything above.
    explained: int = 0

    @property
    def is_blind(self) -> bool:
        """Whether events are missing from the queue this sweep read."""
        return self.refusing or self.partial


def unwatched(monitors: Iterable[SentryMonitor]) -> tuple[SentryMonitor, ...]:
    """The disabled monitors, by project and slug: jobs that nothing is watching."""
    disabled = [monitor for monitor in monitors if monitor.status == MONITOR_DISABLED]
    return tuple(sorted(disabled, key=lambda monitor: (monitor.project, monitor.slug)))


def judge(outcomes: Outcomes, with_disabled: Iterable[Outcomes] = ()) -> tuple[Intake, ...]:
    """The intake of each reported category.

    ``with_disabled`` holds the outcomes of each project that has a disabled monitor.
    Read them before ``outcomes``: a check-in refused between the two reads then counts
    as unexplained, never the other way about.
    """
    judged, explained = _discount(outcomes, _refused_as_invalid(with_disabled))
    intakes = (_judge_one(judged, category) for category in NOUNS)
    return tuple(
        replace(intake, explained=explained) if intake.noun == NOUNS[CATEGORY_MONITOR] else intake
        for intake in intakes
    )


def _is_invalid_monitor(row: OutcomeRow) -> bool:
    return (row.category, row.outcome, row.reason) == (CATEGORY_MONITOR, INVALID, INVALID_MONITOR)


def _refused_as_invalid(projects: Iterable[Outcomes]) -> Counter[str]:
    """``invalid_monitor`` refusals across ``projects``, by day."""
    by_day: Counter[str] = Counter()
    for outcomes in projects:
        for row in filter(_is_invalid_monitor, outcomes.rows):
            by_day.update(dict(zip(outcomes.days, row.counts, strict=True)))
    return by_day


def _discount(outcomes: Outcomes, explained: Counter[str]) -> tuple[Outcomes, int]:
    """``outcomes`` without the explained refusals, and how many of them it held.

    Matched by date, since the two windows differ when midnight falls between the reads.
    """
    rows, taken = [], 0
    for row in outcomes.rows:
        if _is_invalid_monitor(row):
            left = tuple(
                max(count - explained[day], 0)
                for day, count in zip(outcomes.days, row.counts, strict=True)
            )
            taken += sum(row.counts) - sum(left)
            row = replace(row, counts=left)
        rows.append(row)
    return replace(outcomes, rows=tuple(rows)), taken


def _judge_one(outcomes: Outcomes, category: str) -> Intake:
    rows = [row for row in outcomes.rows if row.category == category]
    accepted = _days_with([row for row in rows if row.outcome == ACCEPTED])
    refusals = [row for row in rows if _is_refusal(row)]
    refused = _days_with(refusals)
    last_accepted = max(accepted, default=-1)
    last_refused = max(refused, default=-1)
    refusing = last_refused > last_accepted
    recent = last_refused >= len(outcomes.days) - RECENT_DAYS
    return Intake(
        noun=NOUNS[category],
        since=outcomes.days[0],
        last_accepted=outcomes.days[last_accepted] if accepted else "",
        first_refused=outcomes.days[min(refused)] if refused else "",
        last_refused=outcomes.days[last_refused] if refused else "",
        refused=_by_reason(refusals, max(last_accepted, 0) if refusing else 0),
        refusing=refusing,
        partial=bool(refused) and not refusing and (recent or last_refused == last_accepted),
    )


def _is_refusal(row: OutcomeRow) -> bool:
    if row.outcome == CLIENT_DISCARD:
        return row.reason == BACKOFF
    if row.outcome == INVALID:
        return row.category == CATEGORY_MONITOR
    return row.outcome not in NOT_REFUSED


def _days_with(rows: list[OutcomeRow]) -> set[int]:
    """The positions of the days on which any of ``rows`` counted something."""
    return {day for row in rows for day, count in enumerate(row.counts) if count}


def _by_reason(rows: list[OutcomeRow], first_day: int) -> dict[str, int]:
    """Counts from ``first_day`` on, largest first."""
    totals: Counter[str] = Counter()
    for row in rows:
        totals[row.reason] += sum(row.counts[first_day:])
    return {reason: count for reason, count in totals.most_common() if count}
