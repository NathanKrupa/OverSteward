# ABOUTME: Value objects shared by the Sentry connector, the triage service, and the renderer.
# ABOUTME: Frozen dataclasses only — no I/O, no wire parsing, no environment reads, no rules.

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SentryProject:
    """One project in the Sentry organization.

    Projects are always *enumerated* rather than hardcoded: GS#2187 renames the
    `python` project to `grantspider`, and enumeration makes that a no-op here.
    """

    slug: str
    name: str


@dataclass(frozen=True)
class SentryIssue:
    """One unresolved Sentry issue — the unit of triage.

    ``short_id`` (e.g. ``AIGRANTHELPER-4F``) is the human-facing, stable handle
    and is what the ledger keys on; ``id`` is the numeric handle the write API
    needs.
    """

    id: str
    short_id: str
    project: str
    title: str
    first_seen: str
    permalink: str = ""
    count: int = 0
    last_seen: str = ""


#: What Sentry calls a cron monitor that exists and takes no check-ins.
MONITOR_DISABLED = "disabled"


@dataclass(frozen=True)
class SentryMonitor:
    """One cron monitor. ``project_id`` is the numeric handle the stats API filters on."""

    slug: str
    project: str
    project_id: str
    status: str


#: The event categories whose intake the sweep checks, in Sentry's own names.
CATEGORY_ERROR = "error"
CATEGORY_MONITOR = "monitor"


@dataclass(frozen=True)
class OutcomeRow:
    """What became of one kind of event, one count per day of the :class:`Outcomes` it is in."""

    category: str
    outcome: str
    reason: str
    counts: tuple[int, ...]


@dataclass(frozen=True)
class Outcomes:
    """What Sentry did with the events sent to it, by UTC day, oldest first."""

    days: tuple[str, ...]
    rows: tuple[OutcomeRow, ...]
