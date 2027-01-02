# ABOUTME: Typed shapes for the service-liveness sweep — one state per Railway service.
# ABOUTME: Classification lives here so the client stays a transport and the CLI stays thin.

"""What a service's deployment state means for liveness.

Railway reports a deployment ``status`` plus a ``deploymentStopped`` flag. Neither
alone answers "is this service alive": a scheduled one-shot legitimately ends
``SUCCESS`` **and** stopped, while a long-running service that is stopped is
down. :class:`Health` is that judgement, made once, here.

Both describe the deployment that is **serving**. A newer one that is building, or
that failed and left the old one serving, is judged from the service's deployment
list (OS#430): :func:`newest_over` picks it, and :attr:`ServiceState.health` lets it
override a sound service.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

#: Railway statuses that mean the deployment ended badly.
_FAILED_STATUSES = frozenset({"CRASHED", "FAILED"})

#: Railway statuses that mean a deployment is mid-flight. Not a finding — asking
#: again in a minute is the correct response, not raising an alarm.
_IN_FLIGHT_STATUSES = frozenset(
    {"BUILDING", "DEPLOYING", "INITIALIZING", "QUEUED", "WAITING", "NEEDS_APPROVAL"}
)

#: Railway status for a deployment that came up cleanly.
_SUCCESS = "SUCCESS"

#: A new deployment in one of these came up, so the serving status stands.
_CAME_UP = frozenset({_SUCCESS, "SLEEPING"})

#: A deployment Railway never ran, or took away: whatever came before it decides.
_SET_ASIDE = frozenset({"SKIPPED", "REMOVED", "REMOVING"})


class Health(Enum):
    """The liveness verdict for one service."""

    RUNNING = "running"
    #: Ended cleanly and is stopped — the shape of a scheduled one-shot.
    COMPLETED = "completed"
    #: Ended badly. This is the finding the sweep exists to surface.
    DOWN = "down"
    #: A deployment is in progress; ask again shortly.
    IN_FLIGHT = "in-flight"
    #: A status this code has never seen. Reported, never assumed healthy —
    #: an unknown state and a good state must not print the same.
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Deployment:
    """One entry of a service's deployment list; ``commit`` is empty for an image."""

    id: str
    status: str
    commit: str = ""

    @property
    def health(self) -> Health:
        """What a deployment that is not serving yet says about its service."""
        return Health.RUNNING if self.status in _CAME_UP else _judge(self.status)


def newest_over(serving_id: str, deployments: Sequence[Deployment]) -> Deployment | None:
    """The newest deployment that was run after the serving one; None when there is none.

    ``deployments`` is newest first, as Railway lists them.
    """
    for deployment in deployments:
        if deployment.id == serving_id:
            return None
        if deployment.status not in _SET_ASIDE:
            return deployment
    return None


def _judge(status: str, *, stopped: bool = False) -> Health:
    if status in _FAILED_STATUSES:
        return Health.DOWN
    if status in _IN_FLIGHT_STATUSES:
        return Health.IN_FLIGHT
    if status == _SUCCESS:
        return Health.COMPLETED if stopped else Health.RUNNING
    return Health.UNKNOWN


@dataclass(frozen=True, slots=True)
class ServiceState:
    """One service's deployment state, as reported by Railway."""

    project: str
    name: str
    status: str
    stopped: bool
    #: The latest deployment's id, whose logs hold the crash; empty when Railway named none.
    deployment_id: str = ""
    #: When the latest deployment was created; None when Railway gave no readable time.
    deployed_at: datetime | None = None
    service_id: str = ""
    #: The commit the serving deployment was built from; empty for an image, and
    #: ``unlisted`` when the service's deployment list does not hold it.
    commit: str = ""
    #: A deployment newer than the serving one, from :func:`newest_over`.
    newest: Deployment | None = None
    #: The service's cron expression, in UTC; empty for a service that is not scheduled.
    schedule: str = ""

    @property
    def serving_health(self) -> Health:
        """The verdict on the deployment that is serving, whatever came after it."""
        return _judge(self.status, stopped=self.stopped)

    @property
    def overriding(self) -> Deployment | None:
        """The newer deployment, when it is what the verdict rests on.

        A service that is already down, or in a state nobody knows, stays so
        while its fix builds: production is what is serving.
        """
        if self.newest is None or self.serving_health in (Health.DOWN, Health.UNKNOWN):
            return None
        return None if self.newest.health is Health.RUNNING else self.newest

    @property
    def health(self) -> Health:
        return self.overriding.health if self.overriding else self.serving_health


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


class CronVerdict(Enum):
    """Whether a scheduled service ran when it was last due."""

    FIRED = "fired on schedule"
    #: The run before the last due time has not ended, and Railway skips one behind it.
    RUNNING = "still running"
    #: Deployed too late for its last due time, so its log has no run to hold yet.
    AWAITING = "awaiting its first run"
    #: The finding: no line since the last due time.
    NOT_FIRED = "not fired"
    #: Last due longer ago than Railway keeps a log, so an empty one proves nothing.
    EXPIRED = "not judged: last due before the oldest log Railway keeps"


@dataclass(frozen=True, slots=True)
class CronState:
    """One scheduled service's judgement, with the schedule and times it rests on."""

    project: str
    service: str
    verdict: CronVerdict
    detail: str


@dataclass(frozen=True, slots=True)
class ProjectRef:
    """A Railway project/environment pair the sweep should cover."""

    name: str
    project_id: str
    environment: str = "production"
    heartbeats: tuple[Heartbeat, ...] = ()


@dataclass(frozen=True, slots=True)
class LivenessReport:
    """Every service state the sweep could read, across every project."""

    states: tuple[ServiceState, ...]
    #: Each declared heartbeat's judgement: the cron is not only deployed but still printing its row.
    heartbeats: tuple[HeartbeatState, ...] = ()
    #: Every scheduled service, judged by whether its last due run started.
    crons: tuple[CronState, ...] = ()

    @property
    def findings(self) -> tuple[ServiceState, ...]:
        """States an operator must act on: down, or in a state we cannot classify."""
        return tuple(s for s in self.states if s.health in (Health.DOWN, Health.UNKNOWN))

    @property
    def heartbeat_findings(self) -> tuple[HeartbeatState, ...]:
        """Heartbeats that are missing, absent, stale, unreadable or blind."""
        return tuple(b for b in self.heartbeats if b.problem is not None)

    @property
    def cron_findings(self) -> tuple[CronState, ...]:
        """Scheduled services that did not start when they were last due."""
        return tuple(c for c in self.crons if c.verdict is CronVerdict.NOT_FIRED)


__all__ = [
    "CronState",
    "CronVerdict",
    "Deployment",
    "Health",
    "Heartbeat",
    "HeartbeatState",
    "LivenessReport",
    "ProjectRef",
    "ServiceState",
    "newest_over",
]
