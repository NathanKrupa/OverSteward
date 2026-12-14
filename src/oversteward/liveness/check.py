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

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from oversteward.liveness.client import RailwayConfigError, read_final_line, read_messages, read_project
from oversteward.liveness.heartbeat import Heartbeat, check_heartbeats
from oversteward.liveness.models import LivenessReport, ServiceState


@dataclass(frozen=True, slots=True)
class ProjectRef:
    """A Railway project/environment pair the sweep should cover."""

    name: str
    project_id: str
    environment: str = "production"
    heartbeats: tuple[Heartbeat, ...] = ()


def sweep(
    projects: Sequence[ProjectRef],
    *,
    reader: Callable[..., tuple] = read_project,
    log_reader: Callable[[str, str, ServiceState], list[str]] = read_messages,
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
    states: list = []
    for project in projects:
        states.extend(reader(project.name, project.project_id, project.environment))
    heartbeats = check_heartbeats(projects, states, now or datetime.now(UTC), log_reader)
    return LivenessReport(states=tuple(states), heartbeats=heartbeats)


def crash_line(
    project: ProjectRef,
    state: ServiceState,
    *,
    reader: Callable[[str, str, ServiceState], str] = read_final_line,
) -> str:
    """The final log line of ``state``'s latest deployment, read in its own project.

    Raises :class:`RailwayUnavailableError` when the line cannot be read.
    """
    return reader(project.project_id, project.environment, state)


__all__ = ["ProjectRef", "crash_line", "sweep"]
