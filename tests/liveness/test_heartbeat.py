# ABOUTME: Tests for liveness heartbeats — a cron that must print a fresh row each run, read from its logs.
# ABOUTME: Missing service, stale row, blind verdict: findings; no row only past a deploy's grace window.

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from oversteward.liveness.check import ProjectRef, sweep
from oversteward.liveness.client import RailwayUnavailableError
from oversteward.liveness.config import projects_from_registry
from oversteward.liveness.heartbeat import Heartbeat, check_heartbeats
from oversteward.liveness.models import LivenessReport, ServiceState
from oversteward.liveness.render import render

NOW = datetime(2026, 12, 14, 21, 30, tzinfo=UTC)
BEAT = Heartbeat(
    service="send-cap",
    prefix="send-cap run ",
    max_age_hours=3,
    bad_verdicts=("unreadable", "unconfigured"),
)
PROJECT = ProjectRef(name="threepio", project_id="pid-3", heartbeats=(BEAT,))
def swept(projects, **kwargs):
    """A sweep in which no service is scheduled or has a deployment newer than the one it serves."""
    return sweep(projects, deployments=lambda *_a: (), schedules=lambda *_a: {"": ""}, **kwargs)


CRON = ServiceState("threepio", "send-cap", "SUCCESS", True, deployment_id="dep-1")


def row(ts="2026-12-14T16:10:15-05:00", verdict="over"):
    return f"send-cap run ts={ts} rev=5700bcb verdict={verdict} messages=2 days=8"


def reader_of(messages):
    calls = []

    def read(project_id, environment, state):
        calls.append((project_id, environment, state.name))
        return list(messages)

    read.calls = calls
    return read


def problems(messages, states=(CRON,)):
    (beat,) = check_heartbeats([PROJECT], states, NOW, reader_of(messages))
    return beat


def test_a_fresh_row_is_healthy_and_names_its_age():
    beat = problems(["Starting Container", "OVER 2026-12-12 Sat: 1 first contacts, cap 0", row()])
    assert beat.problem is None
    assert beat.detail == "row 20 min old, verdict=over"


def test_the_last_row_wins_over_an_older_one():
    beat = problems([row(ts="2026-12-14T09:00:00-05:00"), row()])
    assert beat.problem is None


def test_a_row_older_than_the_max_age_is_stale():
    beat = problems([row(ts="2026-12-14T13:29:00-05:00")])  # 3 h 1 min before NOW
    assert beat.problem == "STALE" and "181 min old" in beat.detail


def test_a_row_exactly_at_the_max_age_is_not_stale():
    assert problems([row(ts="2026-12-14T13:30:00-05:00")]).problem is None


def test_no_matching_row_is_a_finding():
    assert problems(["Starting Container", "Traceback (most recent call last):"]).problem == "NO ROW"


def test_an_empty_log_is_a_finding_not_fine():
    assert problems([]).problem == "NO ROW"


def test_a_missing_service_is_a_finding_and_no_log_is_read():
    read = reader_of([row()])
    (beat,) = check_heartbeats([PROJECT], (), NOW, read)
    assert beat.problem == "MISSING"
    assert read.calls == []


def test_a_service_of_the_same_name_in_another_project_does_not_count():
    other = ServiceState("aigranthelper", "send-cap", "SUCCESS", True, deployment_id="dep-9")
    assert problems([row()], states=(other,)).problem == "MISSING"


@pytest.mark.parametrize("verdict", ["unreadable", "unconfigured"])
def test_a_blind_verdict_is_a_finding_even_when_fresh(verdict):
    beat = problems([row(verdict=verdict)])
    assert beat.problem == "VERDICT" and f"verdict={verdict}" in beat.detail


@pytest.mark.parametrize("bad_ts", ["", "yesterday", "2026-12-14T16:10:15"])
def test_a_row_whose_timestamp_cannot_be_read_is_a_finding(bad_ts):
    beat = problems([f"send-cap run ts={bad_ts} verdict=ok"] if bad_ts else ["send-cap run verdict=ok"])
    assert beat.problem == "BAD ROW"


def test_a_log_that_cannot_be_read_is_could_not_look():
    def explode(*_a):
        raise RailwayUnavailableError("railway exited 1")

    with pytest.raises(RailwayUnavailableError):
        check_heartbeats([PROJECT], (CRON,), NOW, explode)


def test_the_sweep_reads_heartbeats_and_reports_them_as_findings():
    report = swept(
        [PROJECT],
        reader=lambda *_a: (CRON,),
        log_reader=reader_of([row(ts="2026-12-14T10:00:00-05:00")]),
        now=NOW,
    )
    assert [b.problem for b in report.heartbeat_findings] == ["STALE"]
    text = render(report)
    assert "threepio/send-cap  STALE" in text
    assert "1 heartbeat(s) checked" in text


def test_a_healthy_heartbeat_is_counted_in_the_clean_summary():
    report = swept([PROJECT], reader=lambda *_a: (CRON,), log_reader=reader_of([row()]), now=NOW)
    assert report.heartbeat_findings == ()
    assert "1 heartbeat(s) checked" in render(report)


def test_a_project_without_heartbeats_reads_no_log():
    read = reader_of([])
    swept([ProjectRef(name="gs", project_id="pid-1")], reader=lambda *_a: (), log_reader=read, now=NOW)
    assert read.calls == []


def test_the_registry_carries_heartbeats_with_their_bad_verdicts():
    (ref,) = projects_from_registry(
        {
            "contexts": [
                {
                    "id": "threepio",
                    "railway": {
                        "project_id": "pid-3",
                        "heartbeats": [
                            {
                                "service": "send-cap",
                                "prefix": "send-cap run ",
                                "max_age_hours": 3,
                                "bad_verdicts": ["unreadable", "unconfigured"],
                            }
                        ],
                    },
                }
            ]
        }
    )
    assert ref.heartbeats == (BEAT,)


def test_a_report_with_no_heartbeats_still_renders():
    assert "All 0 service(s)" in render(LivenessReport(states=()))


def test_the_real_registry_watches_the_send_cap_cron():
    import yaml

    from tests.liveness.test_entrypoint import REPO_ROOT

    registry = yaml.safe_load((REPO_ROOT / "registry.yaml").read_text(encoding="utf-8"))
    (ref,) = [r for r in projects_from_registry(registry) if r.name == "threepio"]
    (beat,) = ref.heartbeats
    assert (beat.service, beat.prefix, beat.max_age_hours) == ("send-cap", "send-cap run ", 3)
    assert set(beat.bad_verdicts) == {"unreadable", "unconfigured"}


def test_a_healthy_heartbeat_still_prints_its_age_beside_other_findings():
    down = ServiceState("threepio", "twenty-server", "CRASHED", False)
    report = swept(
        [PROJECT], reader=lambda *_a: (CRON, down), log_reader=reader_of([row()]), now=NOW
    )
    text = render(report)
    assert "threepio/twenty-server  DOWN" in text
    assert "threepio/send-cap  heartbeat ok  (row 20 min old, verdict=over)" in text


def test_a_line_that_only_mentions_the_prefix_is_not_the_row():
    echo = "Starting: 3p send-cap run ts=2026-12-14T16:10:15-05:00 verdict=ok"
    assert problems([echo]).problem == "NO ROW"


def test_a_row_stamped_in_the_future_is_a_bad_row_not_healthy():
    beat = problems([row(ts="2026-12-14T16:45:00-05:00")])  # 15 min after NOW
    assert beat.problem == "BAD ROW"
    assert "in the future" in beat.detail


def test_a_row_a_moment_ahead_of_this_clock_is_still_healthy():
    beat = problems([row(ts="2026-12-14T16:31:00-05:00")])  # 1 min after NOW: clock skew
    assert beat.problem is None


def test_a_row_without_a_verdict_is_a_bad_row():
    beat = problems(["send-cap run ts=2026-12-14T16:10:15-05:00 rev=5700bcb messages=2"])
    assert beat.problem == "BAD ROW"
    assert "verdict=" in beat.detail


@pytest.mark.parametrize(
    ("states", "messages", "problem"),
    [
        ((), [row()], "MISSING"),
        ((CRON,), ["Starting Container"], "NO ROW"),
        ((CRON,), [row(ts="yesterday")], "BAD ROW"),
        ((CRON,), [row(verdict="unconfigured")], "VERDICT"),
    ],
)
def test_every_heartbeat_problem_reaches_the_findings_headline(states, messages, problem):
    report = swept([PROJECT], reader=lambda *_a: states, log_reader=reader_of(messages), now=NOW)
    assert [b.problem for b in report.heartbeat_findings] == [problem]
    text = render(report)
    assert f"threepio/send-cap  {problem}" in text
    assert "accounted for" not in text
    assert "finding(s)" in text


def test_a_heartbeat_read_asks_railway_for_sixty_lines():
    from oversteward.liveness.client import read_messages

    seen = []

    def runner(cmd):
        seen.append(list(cmd))
        return ""

    read_messages("pid-3", "production", CRON, runner=runner)
    (cmd,) = seen
    assert cmd[cmd.index("--lines") + 1] == "60"


def _deployed(minutes_ago, status="SUCCESS"):
    from datetime import timedelta

    return ServiceState(
        "threepio", "send-cap", status, True, deployment_id="dep-2",
        deployed_at=NOW - timedelta(minutes=minutes_ago),
    )


def test_a_deployment_younger_than_the_max_age_with_no_row_is_awaiting_its_first_run():
    beat = problems(["Starting Container"], states=(_deployed(17),))
    assert beat.problem is None
    assert beat.detail == "deployment 17 min old, no run yet"


def test_a_deployment_older_than_the_max_age_with_no_row_is_a_finding():
    beat = problems(["Starting Container"], states=(_deployed(181),))
    assert beat.problem == "NO ROW"


def test_a_deployment_stamped_in_the_future_gets_no_grace():
    beat = problems([], states=(_deployed(-30),))
    assert beat.problem == "NO ROW"


def test_a_deployment_of_unknown_age_gets_no_grace():
    beat = problems([], states=(CRON,))
    assert beat.problem == "NO ROW"


@pytest.mark.parametrize("status", ["CRASHED", "FAILED", "REMOVED"])
def test_a_fresh_deployment_that_did_not_succeed_gets_no_grace(status):
    beat = problems([], states=(_deployed(10, status),))
    assert beat.problem == "NO ROW"


def test_a_deployment_in_flight_is_awaiting_its_first_run():
    beat = problems([], states=(_deployed(2, "DEPLOYING"),))
    assert beat.problem is None


@pytest.mark.parametrize(
    ("minutes_ago", "problem"),
    [(180, None), (-1, None), (-5, None), (-6, "NO ROW")],
)
def test_the_grace_window_ends_at_the_max_age_and_five_minutes_ahead(minutes_ago, problem):
    beat = problems([], states=(_deployed(minutes_ago),))
    assert beat.problem == problem


def test_a_running_redeployed_cron_in_its_first_run_is_awaiting_its_row():
    from datetime import timedelta

    running = ServiceState(
        "threepio", "send-cap", "SUCCESS", False, deployment_id="dep-2",
        deployed_at=NOW - timedelta(minutes=10),
    )
    beat = problems([], states=(running,))
    assert beat.problem is None
