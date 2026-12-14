# ABOUTME: MIDDLE service for liveness heartbeats — a cron that must print a fresh row on every run.
# ABOUTME: Judges the newest row in the cron's log: missing, no row, stale, unreadable or blind verdict.

"""Whether a scheduled job is still doing its work, not merely still deployed.

A cron service that stops firing keeps its last ``SUCCESS``, so the deployment
state alone reads a dead schedule as healthy. A heartbeat names a row the job
prints as its last line on every run (``send-cap run ts=… verdict=…``); the
sweep finds the newest such row in the service's log and judges it by the
row's own timestamp. A missing service, a log without the row, a row older
than its maximum age, a row whose time cannot be read, and a row whose verdict
says the job could not see are each a finding. One exception: a deploy starts a
fresh log, so a log without the row from a deployment that is running, completed
or in flight, created no more than the maximum age ago and no more than five
minutes ahead of this clock, is awaiting its first run and reads healthy. A log that cannot be read at all is "could not look" and
propagates, never a quiet heartbeat.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from oversteward.liveness.models import Health, ServiceState

if TYPE_CHECKING:
    from oversteward.liveness.check import ProjectRef

MISSING = "MISSING"
NO_ROW = "NO ROW"
BAD_ROW = "BAD ROW"
STALE = "STALE"
VERDICT = "VERDICT"


@dataclass(frozen=True, slots=True)
class Heartbeat:
    """A row ``service`` prints on every run, which must be younger than ``max_age_hours``."""

    service: str
    prefix: str
    max_age_hours: float
    #: Verdicts that mean the job ran but could not do its work.
    bad_verdicts: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class HeartbeatState:
    """One heartbeat's judgement: ``problem`` is None when the row is fresh and sound, or when a
    sound deployment, created within the maximum age (and at most five minutes ahead), has not
    yet reached its first run."""

    project: str
    service: str
    problem: str | None
    detail: str


#: How far ahead of this clock a row may be stamped and still be read: clock skew, not a wrong zone.
_CLOCK_SKEW = timedelta(minutes=5)


def check_heartbeats(
    projects: Sequence[ProjectRef],
    states: Sequence[ServiceState],
    now: datetime,
    read_messages: Callable[[str, str, ServiceState], list[str]],
) -> tuple[HeartbeatState, ...]:
    """Judge every heartbeat the projects declare, reading each service's recent log."""
    results: list[HeartbeatState] = []
    for project in projects:
        for beat in project.heartbeats:
            state = next(
                (s for s in states if s.project == project.name and s.name == beat.service), None
            )
            if state is None:
                results.append(_state(project, beat, MISSING, "no such service in the project"))
                continue
            messages = read_messages(project.project_id, project.environment, state)
            results.append(_judge(project, beat, state, messages, now))
    return tuple(results)


def _judge(
    project: ProjectRef, beat: Heartbeat, state: ServiceState, messages: list[str], now: datetime
) -> HeartbeatState:
    rows = [m for m in messages if m.startswith(beat.prefix)]
    if not rows:
        # A deploy starts a fresh log, so a cron redeployed since its last tick has no row yet.
        # Only a running, completed or in-flight deployment, created no more than the row's max
        # age ago and no more than five minutes ahead of this clock, waits; any other is NO ROW.
        age = now - state.deployed_at if state.deployed_at is not None else None
        sound = state.health in (Health.RUNNING, Health.COMPLETED, Health.IN_FLIGHT)
        if sound and age is not None and -_CLOCK_SKEW <= age <= timedelta(hours=beat.max_age_hours):
            minutes = round(age.total_seconds() / 60)
            return _state(project, beat, None, f"deployment {minutes} min old, no run yet")
        return _state(project, beat, NO_ROW, f"no {beat.prefix.strip()!r} row in the recent log")
    fields = _fields(rows[-1][len(beat.prefix) :])
    try:
        stamped = datetime.fromisoformat(fields.get("ts", ""))
    except ValueError:
        stamped = None
    if stamped is None or stamped.tzinfo is None:
        return _state(project, beat, BAD_ROW, "the newest row carries no readable zoned ts=")
    if stamped - now > _CLOCK_SKEW:
        return _state(project, beat, BAD_ROW, f"the newest row is stamped in the future ({stamped.isoformat()})")
    verdict = fields.get("verdict")
    if not verdict:
        return _state(project, beat, BAD_ROW, "the newest row carries no verdict=")
    minutes = round((now - stamped).total_seconds() / 60)
    detail = f"row {minutes} min old, verdict={verdict}"
    if now - stamped > timedelta(hours=beat.max_age_hours):
        return _state(project, beat, STALE, f"{detail}; max {beat.max_age_hours:g} h")
    if verdict in beat.bad_verdicts:
        return _state(project, beat, VERDICT, detail)
    return _state(project, beat, None, detail)


def _fields(text: str) -> dict[str, str]:
    pairs = (part.partition("=") for part in text.split())
    return {key: value for key, sep, value in pairs if sep}


def _state(project: ProjectRef, beat: Heartbeat, problem: str | None, detail: str) -> HeartbeatState:
    return HeartbeatState(project=project.name, service=beat.service, problem=problem, detail=detail)


__all__ = ["Heartbeat", "HeartbeatState", "check_heartbeats"]
