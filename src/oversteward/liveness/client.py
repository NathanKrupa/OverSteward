# ABOUTME: INNER connector for Railway — reads service deployment state and crash lines via the CLI.
# ABOUTME: Transport only; what a state means for liveness is decided in models.py.

"""Read Railway service state, and the final log line of a deployment.

The CLI is the estate's standard connection procedure for Railway (the MCP
servers churn transport), so this shells out to ``railway service list --json``
and ``railway logs --json`` rather than reaching for the GraphQL API.

``--project`` requires ``--environment``, which is why both are always passed:
without the pair the CLI falls back to whatever directory it was invoked from,
and a sweep that silently reports on the wrong project is worse than one that
refuses.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime

from oversteward.liveness.models import Deployment, ServiceState

#: Raised when Railway cannot be read — the "I could not look" case, which must
#: never be reported as "I found nothing".
class RailwayUnavailableError(RuntimeError):
    """Railway could not be reached, or answered with something unreadable."""


class RailwayConfigError(RuntimeError):
    """No projects were configured, so there was nothing to look at."""


_TIMEOUT_SECONDS = 120


def _run(command: Sequence[str]) -> str:
    """Execute ``command``, returning stdout; never echo the command on failure.

    ``check=True`` would re-raise argv into the traceback, which is how a token
    on a command line reaches a transcript. Nothing here carries a secret today,
    but the estate's credential-hygiene rule is about the shape, not the case.
    """
    try:
        completed = subprocess.run(  # noqa: S603 - fixed argv, no shell
            list(command),
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_SECONDS,
        )
    except FileNotFoundError:
        raise RailwayUnavailableError("railway CLI not found on PATH") from None
    except subprocess.TimeoutExpired:
        raise RailwayUnavailableError(
            f"railway did not answer within {_TIMEOUT_SECONDS}s"
        ) from None
    if completed.returncode != 0:
        raise RailwayUnavailableError(
            f"railway exited {completed.returncode} running `railway {command[1]}`"
        )
    return completed.stdout


def read_project(
    project_name: str,
    project_id: str,
    environment: str,
    *,
    runner: Callable[[Sequence[str]], str] = _run,
) -> tuple[ServiceState, ...]:
    """Every service's deployment state for one project/environment."""
    raw = runner(
        [
            "railway",
            "service",
            "list",
            "--json",
            "--project",
            project_id,
            "--environment",
            environment,
        ]
    )
    payload = _list(raw, project_name)
    return tuple(
        ServiceState(
            project=project_name,
            name=str(service.get("name") or "<unnamed>"),
            status=str(service.get("status") or ""),
            stopped=bool(service.get("deploymentStopped")),
            deployment_id=str(service.get("deploymentId") or ""),
            deployed_at=_created_at(service.get("latestDeployment")),
            service_id=str(service.get("id") or ""),
        )
        for service in payload
    )


def _list(raw: str, subject: str) -> list:
    """The JSON list Railway sent about ``subject``; anything else is "could not look"."""
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RailwayUnavailableError(f"railway sent unparseable JSON for {subject}: {exc}") from None
    if not isinstance(payload, list):
        raise RailwayUnavailableError(
            f"railway sent {type(payload).__name__}, expected a list, for {subject}"
        )
    return payload


#: Deployments read per service. All that is wanted is what is newer than the serving
#: one, which was the newest on every service measured (OS#430).
_DEPLOYMENTS = 20


def read_deployments(
    project_id: str,
    environment: str,
    state: ServiceState,
    *,
    runner: Callable[[Sequence[str]], str] = _run,
) -> tuple[Deployment, ...]:
    """The service's recent deployments, newest first: id, status and commit only.

    Each entry's ``meta`` holds far more, and none of it is kept.
    """
    raw = runner(
        [
            "railway",
            "deployment",
            "list",
            "--json",
            "--limit",
            str(_DEPLOYMENTS),
            "--service",
            state.service_id or state.name,
            "--project",
            project_id,
            "--environment",
            environment,
        ]
    )
    subject = f"the deployments of {state.name}"
    entries = _list(raw, subject)
    if not all(isinstance(entry, dict) for entry in entries):
        raise RailwayUnavailableError(f"railway sent an entry that is no deployment for {subject}")
    return tuple(
        Deployment(
            id=str(entry.get("id") or ""),
            status=str(entry.get("status") or ""),
            commit=str((entry.get("meta") or {}).get("commitHash") or ""),
        )
        for entry in entries
    )


def _created_at(deployment: object) -> datetime | None:
    """The deployment's zoned creation time, or None when Railway gave none it could read."""
    return _zoned(deployment.get("createdAt")) if isinstance(deployment, dict) else None


def _zoned(text: object) -> datetime | None:
    try:
        stamped = datetime.fromisoformat(str(text or ""))
    except ValueError:
        return None
    return stamped if stamped.tzinfo is not None else None


def read_schedules(
    project_id: str,
    environment: str,
    *,
    runner: Callable[[Sequence[str]], str] = _run,
) -> dict[str, str]:
    """Each service's cron expression by service id; empty for one that is not scheduled.

    ``railway status`` is the CLI's only read that carries schedules, and nothing else it
    sends is kept. A payload without the field raises: read as "no schedules", it would
    turn every cron into a service nobody judges.
    """
    raw = runner(
        ["railway", "status", "--json", "--project", project_id, "--environment", environment]
    )
    try:
        environments = [edge["node"] for edge in json.loads(raw)["environments"]["edges"]]
        (wanted,) = [node for node in environments if node["name"] == environment]
        services = [edge["node"] for edge in wanted["serviceInstances"]["edges"]]
        return {str(node["serviceId"]): str(node["cronSchedule"] or "") for node in services}
    except (ValueError, KeyError, TypeError):
        raise RailwayUnavailableError(
            f"railway sent no readable schedules for the {environment} environment"
        ) from None


def read_scheduled_project(
    project_name: str,
    project_id: str,
    environment: str,
    *,
    runner: Callable[[Sequence[str]], str] = _run,
) -> tuple[ServiceState, ...]:
    """:func:`read_project`, each state carrying its schedule.

    A service the schedules do not name raises: nobody said whether it is a cron.
    """
    states = read_project(project_name, project_id, environment, runner=runner)
    schedules = read_schedules(project_id, environment, runner=runner)
    for state in states:
        if state.service_id not in schedules:
            raise RailwayUnavailableError(
                f"railway did not say whether {project_name}/{state.name} is scheduled"
            )
    return tuple(replace(state, schedule=schedules[state.service_id]) for state in states)


#: Log lines fetched to find the final one: enough to step over trailing blank lines.
_LOG_LINES = 20


def _entries(raw: str, service: str) -> list[object]:
    try:
        return [json.loads(line) for line in raw.splitlines() if line.strip()]
    except json.JSONDecodeError:
        raise RailwayUnavailableError(f"railway sent an unparseable log line for {service}") from None


def _messages(raw: str, service: str) -> list[str]:
    messages = []
    for entry in _entries(raw, service):
        message = entry.get("message") if isinstance(entry, dict) else None
        if isinstance(message, str) and message.strip():
            messages.append(message.strip())
    return messages


#: Log lines fetched for a heartbeat: enough to reach the newest row past a run's
#: per-day lines (eight at most for the send-cap run) and the container's own.
_HEARTBEAT_LOG_LINES = 60


def read_messages(
    project_id: str,
    environment: str,
    state: ServiceState,
    *,
    runner: Callable[[Sequence[str]], str] = _run,
    lines: int = _HEARTBEAT_LOG_LINES,
) -> list[str]:
    """The recent non-blank log messages of the service's latest deployment, oldest first.

    An empty list is an answer (the job printed nothing); a deployment with no id
    or an unreadable payload raises, since that is "could not look".
    """
    return _messages(_read_log(project_id, environment, state, runner, lines), state.name)


#: Log lines fetched to date a cron's newest one. A job's own stamps can leave the last
#: few slightly out of order, so the latest of them is taken, not the last.
_STAMP_LOG_LINES = 5


def read_log_times(
    project_id: str,
    environment: str,
    state: ServiceState,
    *,
    runner: Callable[[Sequence[str]], str] = _run,
) -> list[datetime]:
    """When each of the newest lines of the service's latest deployment was written.

    An empty list is an answer (the log is empty); a line with no readable zoned
    timestamp raises, since a job cannot be dated by it. No message is kept.
    """
    raw = _read_log(project_id, environment, state, runner, _STAMP_LOG_LINES)
    times = []
    for entry in _entries(raw, state.name):
        stamped = _zoned(entry.get("timestamp")) if isinstance(entry, dict) else None
        if stamped is None:
            raise RailwayUnavailableError(
                f"railway sent a log line with no readable zoned timestamp for {state.name}"
            )
        times.append(stamped)
    return times


def _read_log(
    project_id: str,
    environment: str,
    state: ServiceState,
    runner: Callable[[Sequence[str]], str],
    lines: int,
) -> str:
    if not state.deployment_id:
        raise RailwayUnavailableError(f"railway named no deployment for {state.name}")
    return runner(
        [
            "railway",
            "logs",
            state.deployment_id,
            "--deployment",
            "--json",
            "--lines",
            str(lines),
            "--project",
            project_id,
            "--environment",
            environment,
            "--service",
            state.name,
        ]
    )


def read_final_line(
    project_id: str,
    environment: str,
    state: ServiceState,
    *,
    runner: Callable[[Sequence[str]], str] = _run,
) -> str:
    """The last non-blank log message of the service's latest deployment.

    For a crashed one-shot this is normally the line it died on (measured on
    one crashed cron service, not on every shape of crash); a signature that
    misses it fails toward the alarm, never a mute. A deployment with no
    id, or logs with no message at all, raise rather than return an empty line:
    an empty line would read as "a crash that matched nothing", not as "could
    not look".
    """
    messages = read_messages(project_id, environment, state, runner=runner, lines=_LOG_LINES)
    if not messages:
        raise RailwayUnavailableError(f"railway sent no log lines for {state.name}")
    return messages[-1]


__all__ = [
    "RailwayConfigError",
    "RailwayUnavailableError",
    "read_deployments",
    "read_final_line",
    "read_log_times",
    "read_messages",
    "read_project",
    "read_scheduled_project",
    "read_schedules",
]
