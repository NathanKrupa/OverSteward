# ABOUTME: MIDDLE judgement for scheduled jobs — did the last due run start, by its own log's stamps.
# ABOUTME: Fired, still running, awaiting a first run, not fired, or past what Railway keeps.

"""Whether each cron fired when its schedule was last due (OS#975).

A cron that stops firing keeps its last ``SUCCESS``, so its deployment state reads a
dead schedule as completed. Railway stamps every log line, so a cron whose newest line
is older than its last due time has not run since. Every service with a schedule is
judged; nothing is declared per job.

**What this proves is that the job started and wrote a line, not that it did its
work.** A run that exits non-zero is reported as down from its deployment state, and a
job that can run while blind needs a ``heartbeats`` entry as well.

A line written since the due time may also come from an earlier run that has not ended.
Railway skipped the due run then, and the cron still reads as fired; a stuck run that
keeps logging reads so for as long as it logs.

**A job that prints nothing** still reads as fired, because Railway itself writes a
``Starting Container`` line for each run (measured 2027-01-02: one per run on the 11
services whose logs were counted). Were that line to go, a silent job would read as not
fired: the alarm, never a false calm.

**A cron redeployed after every due time is always awaiting its first run**, since a
deployment starts a fresh log. One that is dead is caught once a due time passes with
no deploy behind it.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta

from oversteward.liveness.client import RailwayUnavailableError
from oversteward.liveness.models import CronState, CronVerdict, Health, ServiceState
from oversteward.liveness.schedule import ScheduleError, parse

#: How long after its due time a run may take to write its first line. Railway started
#: about 1,170 measured runs at most 5 minutes late. Only the start matters: a run that
#: logs for hours is after its due time from its first line on.
GRACE = timedelta(minutes=15)

#: How long before a due time a deployment may be created and still have missed it: it is
#: stamped when its build starts, and the deployment it replaces takes that run.
_BUILD = timedelta(minutes=15)

#: How far ahead of this clock a line may be stamped: skew, not a wrong zone.
_CLOCK_SKEW = timedelta(minutes=5)

#: Railway kept lines for 30 days on the one log old enough to show it (2027-01-02). An
#: empty log says nothing about a run due longer ago than this, a day inside that.
_LOG_KEPT = timedelta(days=29)


def judge_cron(state: ServiceState, stamps: Sequence[datetime], now: datetime) -> CronState:
    """Judge one scheduled service by ``stamps``, the times of its newest log lines.

    Raises :class:`RailwayUnavailableError` when its schedule is not understood, a line is
    stamped in the future, or neither a line nor a deployment time is there to judge by.
    """
    subject = f"{state.project}/{state.name}"
    newest = max(stamps, default=None)
    if newest is not None and newest - now > _CLOCK_SKEW:
        raise RailwayUnavailableError(f"the newest log line of {subject} is stamped in the future")
    try:
        schedule = parse(state.schedule)
        due = schedule.last_due(now - GRACE)
        due_before = schedule.last_due(due - timedelta(minutes=1))
    except ScheduleError as exc:
        raise RailwayUnavailableError(f"{subject}: {exc}") from None
    verdict = _verdict(state, newest, due, due_before, now)
    line = f"newest line {_age(now - newest)} old" if newest else "no line in its log"
    detail = f"schedule {state.schedule}, last due {due:%Y-%m-%d %H:%M} UTC, {line}"
    return CronState(state.project, state.name, verdict, detail)


def _verdict(
    state: ServiceState,
    newest: datetime | None,
    due: datetime,
    due_before: datetime,
    now: datetime,
) -> CronVerdict:
    if newest is not None and newest >= due:
        return CronVerdict.FIRED
    deployed = state.deployed_at
    if deployed is not None and due - _BUILD < deployed <= now + _CLOCK_SKEW:
        return CronVerdict.AWAITING
    if newest is None:
        if deployed is None:
            raise RailwayUnavailableError(
                f"{state.project}/{state.name} has no log line and no readable deployment time"
            )
        return CronVerdict.EXPIRED if now - due > _LOG_KEPT else CronVerdict.NOT_FIRED
    # Railway shows a cron as running only while a run is going (watched 2027-01-02), and by
    # its documentation skips a run due meanwhile. One silent for a whole further period is
    # stuck, and is holding every run behind it.
    running = state.serving_health in (Health.RUNNING, Health.IN_FLIGHT)
    return CronVerdict.RUNNING if running and newest >= due_before else CronVerdict.NOT_FIRED


def _age(age: timedelta) -> str:
    hours = age.total_seconds() / 3600
    return f"{hours:.1f} h" if hours < 48 else f"{hours / 24:.1f} days"


__all__ = ["GRACE", "judge_cron"]
