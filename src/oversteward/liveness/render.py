# ABOUTME: Renders the liveness report for the terminal — findings first, then the tally.
# ABOUTME: A clean estate says how many services it actually checked, never just "ok".

"""Format a :class:`LivenessReport`.

A clean result prints the count it checked. "All 20 services running" is a
measurement; "ok" is a claim, and the two read identically when the instrument
is broken — which is the confusion this whole sweep exists to end.
"""

from __future__ import annotations

from collections import Counter

from oversteward.liveness.models import CronVerdict, Health, LivenessReport, ServiceState


def render(report: LivenessReport) -> str:
    tally = Counter(state.health for state in report.states)
    checked = len(report.states)
    summary = (
        f"{tally[Health.RUNNING]} running · {tally[Health.COMPLETED]} completed · "
        f"{tally[Health.IN_FLIGHT]} in-flight · {tally[Health.DOWN]} down · "
        f"{tally[Health.UNKNOWN]} unknown"
    )

    beats = f"{len(report.heartbeats)} heartbeat(s) checked"
    findings = report.findings
    stale = report.heartbeat_findings
    missed = report.cron_findings
    crons = _cron_tally(report)
    if not findings and not stale and not missed:
        healthy = "; ".join(f"{b.project}/{b.service} {b.detail}" for b in report.heartbeats)
        tail = f" — {healthy}" if healthy else ""
        clean = f"All {checked} service(s) accounted for — {summary}. {beats}{tail}. {crons}."
        return "\n".join([clean, *_cron_lines(report), *_deployment_lines(report)])

    lines = [
        f"{len(findings) + len(stale) + len(missed)} finding(s) "
        f"({checked} service(s) checked — {summary}; {beats}; {crons}):",
        "",
    ]
    for state in findings:
        lines.append(
            f"  {state.project}/{state.name}  {state.health.value.upper()}  "
            f"({_why(state)})"
        )
    for cron in missed:
        lines.append(f"  {cron.project}/{cron.service}  NOT FIRED  ({cron.detail})")
    for beat in stale:
        lines.append(f"  {beat.project}/{beat.service}  {beat.problem}  ({beat.detail})")
    for beat in report.heartbeats:
        if beat.problem is None:
            lines.append(f"  {beat.project}/{beat.service}  heartbeat ok  ({beat.detail})")
    return "\n".join([*lines, *_cron_lines(report), *_deployment_lines(report)])


def _cron_tally(report: LivenessReport) -> str:
    """How many crons fired, always, then how many landed in each other verdict any reached."""
    counts = Counter(cron.verdict for cron in report.crons)
    others = [v for v in CronVerdict if v is not CronVerdict.FIRED and counts[v]]
    fired = f"{counts[CronVerdict.FIRED]} cron(s) {CronVerdict.FIRED.value}"
    return ", ".join([fired, *(f"{counts[v]} {v.value}" for v in others)])


def _cron_lines(report: LivenessReport) -> list[str]:
    """Each cron that is neither a finding nor proved to have fired, and what it was judged on."""
    told = (CronVerdict.FIRED, CronVerdict.NOT_FIRED)
    return [
        f"Cron {cron.verdict.value}: {cron.project}/{cron.service} ({cron.detail})."
        for cron in report.crons
        if cron.verdict not in told
    ]


def _why(state: ServiceState) -> str:
    newer = state.overriding
    if newer is None:
        return f"status={state.status or '<none>'}, stopped={state.stopped}"
    return (
        f"new deployment {newer.status or '<none>'} at {_short(newer.commit)}; "
        f"{_short(state.commit)} still serves, status={state.status}"
    )


def _short(commit: str) -> str:
    return commit[:8] or "no commit"


def _deployment_lines(report: LivenessReport) -> list[str]:
    """The deployments on their way, then which commit each project's services serve."""
    lines = []
    moving = [s for s in report.states if s.health is Health.IN_FLIGHT]
    if moving:
        named = ", ".join(
            f"{s.project}/{s.name} ({s.overriding.status} {_short(s.overriding.commit)})"
            if s.overriding
            else f"{s.project}/{s.name} ({s.status} {_short(s.commit)})"
            for s in moving
        )
        lines.append(f"In flight: {named}.")
    projects = dict.fromkeys(state.project for state in report.states)
    if projects:
        lines.append("Serving: " + "; ".join(_serving(report, project) for project in projects) + ".")
    return lines


def _serving(report: LivenessReport, project: str) -> str:
    commits = Counter(_short(s.commit) for s in report.states if s.project == project)
    return f"{project} " + ", ".join(f"{commit} ({n})" for commit, n in commits.most_common())


__all__ = ["render"]
