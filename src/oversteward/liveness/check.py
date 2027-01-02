# ABOUTME: MIDDLE service for the liveness sweep — reads every configured project, one report.
# ABOUTME: Refuses rather than reports when it could not look; that distinction is the point.

"""Sweep every configured Railway project for services that are not running.

The estate's observability is otherwise entirely pull-on-errors, and a process
that is not running raises no error. `embedding` sat CRASHED for two days in
August 2026 while the Sentry sweep reported inbox zero throughout (OS#353).

The contract this holds to is the one the Sentry pass already states: **"I found
nothing" and "I could not look" must never print the same.** A project that
cannot be read raises rather than contributing an empty list.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime

from oversteward.liveness.client import (
    RailwayConfigError,
    RailwayUnavailableError,
    read_deployments,
    read_final_line,
    read_log_times,
    read_messages,
    read_project,
    read_schedules,
)
from oversteward.liveness.crons import judge_cron
from oversteward.liveness.heartbeat import check_heartbeats
from oversteward.liveness.models import (
    Deployment,
    LivenessReport,
    ProjectRef,
    ServiceState,
    newest_over,
)

DeploymentReader = Callable[[str, str, ServiceState], Sequence[Deployment]]

#: Calls to Railway made at once. A deployment list takes most of a second, a log about two.
_READERS = 16

#: What stands for the commit of a serving deployment its own list does not hold.
_UNLISTED = "unlisted"


def sweep(
    projects: Sequence[ProjectRef],
    *,
    reader: Callable[..., tuple] = read_project,
    deployments: DeploymentReader = read_deployments,
    log_reader: Callable[[str, str, ServiceState], list[str]] = read_messages,
    schedules: Callable[[str, str], Mapping[str, str]] = read_schedules,
    log_times: Callable[[str, str, ServiceState], Sequence[datetime]] = read_log_times,
    now: datetime | None = None,
) -> LivenessReport:
    """Read every project and return one report.

    Raises :class:`RailwayConfigError` when asked to sweep nothing — an empty
    configuration is a misconfiguration, not a clean estate. Any project that
    cannot be read propagates :class:`RailwayUnavailableError` rather than being
    silently skipped: a partial sweep reported as complete is the failure mode
    this whole instrument exists to remove.
    """
    if not projects:
        raise RailwayConfigError(
            "no Railway projects configured — nothing to sweep. Add them to registry.yaml."
        )
    with ThreadPoolExecutor(_READERS) as pool:
        timetables = pool.map(lambda p: schedules(p.project_id, p.environment), projects)
        found = [
            (project, _with_schedule(state, timetable))
            for project, timetable in zip(projects, timetables, strict=True)
            for state in reader(project.name, project.project_id, project.environment)
        ]
        states = list(pool.map(lambda pair: _with_newest(*pair, deployments), found))
        now = now or datetime.now(UTC)
        scheduled = [(project, state) for project, state in found if state.schedule]
        crons = tuple(
            pool.map(
                lambda pair: judge_cron(
                    pair[1], log_times(pair[0].project_id, pair[0].environment, pair[1]), now
                ),
                scheduled,
            )
        )
    heartbeats = check_heartbeats(projects, states, now, log_reader)
    return LivenessReport(states=tuple(states), heartbeats=heartbeats, crons=crons)


def _with_schedule(state: ServiceState, timetable: Mapping[str, str]) -> ServiceState:
    """``state`` with its schedule; a service the timetable does not hold is "could not look"."""
    try:
        return replace(state, schedule=timetable[state.service_id])
    except KeyError:
        raise RailwayUnavailableError(
            f"railway did not say whether {state.project}/{state.name} is scheduled"
        ) from None


def _with_newest(
    project: ProjectRef, state: ServiceState, deployments: DeploymentReader
) -> ServiceState:
    """``state`` with the commit it serves and any deployment newer than the serving one."""
    listed = deployments(project.project_id, project.environment, state)
    commit = next((d.commit for d in listed if d.id == state.deployment_id), _UNLISTED)
    return replace(state, commit=commit, newest=newest_over(state.deployment_id, listed))


def crash_line(
    project: ProjectRef,
    state: ServiceState,
    *,
    reader: Callable[[str, str, ServiceState], str] = read_final_line,
) -> str:
    """The final log line of the deployment ``state`` is judged on, read in its own project.

    Raises :class:`RailwayUnavailableError` when the line cannot be read.
    """
    if state.overriding is not None:
        state = replace(state, deployment_id=state.overriding.id)
    return reader(project.project_id, project.environment, state)


__all__ = ["ProjectRef", "crash_line", "sweep"]
