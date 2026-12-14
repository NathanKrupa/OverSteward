# ABOUTME: Renders the liveness report for the terminal — findings first, then the tally.
# ABOUTME: A clean estate says how many services it actually checked, never just "ok".

"""Format a :class:`LivenessReport`.

A clean result prints the count it checked. "All 20 services running" is a
measurement; "ok" is a claim, and the two read identically when the instrument
is broken — which is the confusion this whole sweep exists to end.
"""

from __future__ import annotations

from collections import Counter

from oversteward.liveness.models import Health, LivenessReport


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
    if not findings and not stale:
        healthy = "; ".join(f"{b.project}/{b.service} {b.detail}" for b in report.heartbeats)
        tail = f" — {healthy}" if healthy else ""
        return f"All {checked} service(s) accounted for — {summary}. {beats}{tail}."

    lines = [
        f"{len(findings) + len(stale)} finding(s) ({checked} service(s) checked — {summary}; {beats}):",
        "",
    ]
    for state in findings:
        lines.append(
            f"  {state.project}/{state.name}  {state.health.value.upper()}  "
            f"(status={state.status or '<none>'}, stopped={state.stopped})"
        )
    for beat in stale:
        lines.append(f"  {beat.project}/{beat.service}  {beat.problem}  ({beat.detail})")
    for beat in report.heartbeats:
        if beat.problem is None:
            lines.append(f"  {beat.project}/{beat.service}  heartbeat ok  ({beat.detail})")
    return "\n".join(lines)


__all__ = ["render"]
