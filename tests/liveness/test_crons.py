# ABOUTME: Tests for whether each scheduled service fired, judged by its own log lines' stamps.
# ABOUTME: Both sides of the line for every cadence, the cron arithmetic, and every refusal.

"""OS#975: a cron that stops firing keeps its last ``SUCCESS``, so only its log can tell."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from oversteward.brief.compose import liveness_urgent
from oversteward.liveness.check import sweep
from oversteward.liveness.client import (
    RailwayUnavailableError,
    read_log_times,
    read_scheduled_project,
    read_schedules,
)
from oversteward.liveness.crons import judge_cron
from oversteward.liveness.models import CronVerdict, ProjectRef, ServiceState
from oversteward.liveness.render import render
from oversteward.liveness.schedule import ScheduleError, parse

NOW = datetime(2027, 1, 2, 14, 30, tzinfo=UTC)
LONG_AGO = datetime(2026, 11, 1, tzinfo=UTC)
PROJECT = ProjectRef("shop", "pid-1")


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def _cron(schedule="0 5 * * *", *, stopped=True, deployed=LONG_AGO, status="SUCCESS") -> ServiceState:
    return ServiceState(
        "shop", "tidy", status, stopped, "dep-1", deployed, service_id="svc-1", schedule=schedule
    )


def _verdict(*stamps: str, now=NOW, **cron) -> CronVerdict:
    return judge_cron(_cron(**cron), [_at(s) for s in stamps], now).verdict


CADENCES = [
    ("*/15 * * * *", "2027-01-02T14:15:00"),
    ("7 * * * *", "2027-01-02T14:07:00"),
    ("0 */6 * * *", "2027-01-02T12:00:00"),
    ("0 3,9,15,21 * * *", "2027-01-02T09:00:00"),
    ("0 5 * * *", "2027-01-02T05:00:00"),
    ("0 7 * * 0", "2026-12-27T07:00:00"),
    ("0 14 * * 1", "2026-12-28T14:00:00"),
    ("0 8 1 * *", "2027-01-01T08:00:00"),
]


class TestEachCadence:
    @pytest.mark.parametrize(("schedule", "due"), CADENCES)
    def test_a_newest_line_before_the_last_due_run_is_a_finding(self, schedule, due):
        """The issue's negative fixture."""
        before = (_at(due) - timedelta(seconds=1)).isoformat()[:19]
        assert _verdict(before, schedule=schedule) is CronVerdict.NOT_FIRED

    @pytest.mark.parametrize(("schedule", "due"), CADENCES)
    def test_a_line_at_or_after_the_last_due_run_fired(self, schedule, due):
        assert _verdict(due, schedule=schedule) is CronVerdict.FIRED


class TestTheGrace:
    def test_a_run_due_less_than_the_grace_ago_is_not_yet_asked_for(self):
        yesterday = "2027-01-01T05:02:00"
        assert _verdict(yesterday, now=_at("2027-01-02T05:14:59")) is CronVerdict.FIRED
        assert _verdict(yesterday, now=_at("2027-01-02T05:15:00")) is CronVerdict.NOT_FIRED

    def test_a_long_run_is_judged_by_its_newest_line_wherever_it_has_got_to(self):
        assert _verdict("2027-01-02T05:02:00", "2027-01-02T08:40:00") is CronVerdict.FIRED

    def test_the_latest_stamp_counts_whatever_order_the_lines_came_in(self):
        assert _verdict("2027-01-02T05:02:00", "2027-01-01T05:02:00") is CronVerdict.FIRED


class TestStillRunning:
    """A run past its next due time holds that one back; Railway skips it."""

    HOURLY = "0 * * * *"  # at NOW, last due 14:00 and before that 13:00

    @pytest.mark.parametrize(("status", "stopped"), [("SUCCESS", False), ("DEPLOYING", True)])
    def test_an_overrunning_job_is_no_finding(self, status, stopped):
        verdict = _verdict("2027-01-02T13:00:00", schedule=self.HOURLY, status=status, stopped=stopped)
        assert verdict is CronVerdict.RUNNING

    def test_one_silent_for_a_whole_further_period_is_stuck(self):
        verdict = _verdict("2027-01-02T12:59:59", schedule=self.HOURLY, stopped=False)
        assert verdict is CronVerdict.NOT_FIRED

    def test_a_job_that_has_ended_gets_no_such_allowance(self):
        assert _verdict("2027-01-02T13:00:00", schedule=self.HOURLY) is CronVerdict.NOT_FIRED

    def test_a_crashed_job_gets_no_such_allowance(self):
        verdict = _verdict("2027-01-02T13:00:00", schedule=self.HOURLY, status="CRASHED", stopped=False)
        assert verdict is CronVerdict.NOT_FIRED


class TestAwaitingItsFirstRun:
    def test_deployed_since_the_last_due_run(self):
        assert _verdict(deployed=_at("2027-01-02T05:01:00")) is CronVerdict.AWAITING

    def test_judged_like_any_other_once_a_due_time_has_passed(self):
        deployed = _at("2027-01-01T12:00:00")
        assert _verdict(deployed=deployed, now=_at("2027-01-02T05:14:00")) is CronVerdict.AWAITING
        assert _verdict(deployed=deployed, now=_at("2027-01-02T05:15:00")) is CronVerdict.NOT_FIRED

    def test_a_build_still_going_at_the_due_time_missed_it(self):
        assert _verdict(deployed=_at("2027-01-02T04:45:01")) is CronVerdict.AWAITING
        assert _verdict(deployed=_at("2027-01-02T04:45:00")) is CronVerdict.NOT_FIRED

    def test_a_deployment_stamped_in_the_future_does_not_excuse_a_dead_cron(self):
        assert _verdict(deployed=NOW + timedelta(minutes=5)) is CronVerdict.AWAITING
        assert _verdict(deployed=NOW + timedelta(minutes=6)) is CronVerdict.NOT_FIRED

    def test_a_run_since_the_deploy_is_a_run(self):
        fired = _verdict("2027-01-02T05:03:00", deployed=_at("2027-01-02T04:50:00"))
        assert fired is CronVerdict.FIRED


class TestAnEmptyLog:
    def test_is_a_finding_while_railway_would_still_hold_the_run(self):
        now = _at("2026-12-30T08:00:00")  # 29 days after the run due on the 1st
        assert _verdict(schedule="0 8 1 * *", now=now) is CronVerdict.NOT_FIRED

    def test_says_nothing_once_the_run_is_older_than_the_log_railway_keeps(self):
        now = _at("2026-12-30T08:00:01")
        assert _verdict(schedule="0 8 1 * *", now=now) is CronVerdict.EXPIRED

    def test_an_old_line_still_proves_the_run_was_missed(self):
        verdict = _verdict("2026-12-01T07:00:00", schedule="0 8 1 * *", now=_at("2026-12-31T00:00:00"))
        assert verdict is CronVerdict.NOT_FIRED


class TestCouldNotLook:
    def test_a_schedule_not_understood(self):
        with pytest.raises(RailwayUnavailableError, match="shop/tidy.*MON"):
            _verdict("2027-01-02T14:00:00", schedule="0 9 * * MON")

    def test_a_line_stamped_in_the_future(self):
        assert _verdict("2027-01-02T14:35:00") is CronVerdict.FIRED
        with pytest.raises(RailwayUnavailableError, match="future"):
            _verdict("2027-01-02T14:35:01")

    def test_neither_a_line_nor_a_deployment_time(self):
        with pytest.raises(RailwayUnavailableError, match="no log line and no readable deployment"):
            _verdict(deployed=None)

    def test_an_old_line_needs_no_deployment_time(self):
        assert _verdict("2027-01-01T05:00:00", deployed=None) is CronVerdict.NOT_FIRED


def _status(*services, environment="production"):
    edges = [{"node": dict(zip(("serviceId", "cronSchedule"), s, strict=False))} for s in services]
    node = {"name": environment, "serviceInstances": {"edges": edges}}
    return json.dumps({"environments": {"edges": [{"node": node}]}})


class TestReadSchedules:
    def test_each_service_with_its_schedule_or_none(self):
        raw = _status(("svc-1", "0 5 * * *"), ("svc-2", None))
        found = read_schedules("pid", "production", runner=lambda _cmd: raw)
        assert found == {"svc-1": "0 5 * * *", "svc-2": ""}

    def test_passes_both_project_and_environment(self):
        seen = []
        read_schedules(
            "pid-9", "staging", runner=lambda cmd: seen.extend(cmd) or _status(environment="staging")
        )
        assert seen[:3] == ["railway", "status", "--json"]
        assert seen[seen.index("--project") + 1] == "pid-9"
        assert seen[seen.index("--environment") + 1] == "staging"

    @pytest.mark.parametrize(
        "raw",
        [
            "not json", "[]", "{}", '{"environments": null}',
            _status(("svc-1",)),
            _status(("svc-1", "0 5 * * *"), environment="staging"),
        ],
    )  # fmt: skip
    def test_a_payload_that_does_not_say_is_could_not_look(self, raw):
        """A service sent without ``cronSchedule`` must not read as one with no schedule."""
        with pytest.raises(RailwayUnavailableError, match="no readable schedules"):
            read_schedules("pid", "production", runner=lambda _cmd: raw)


class TestReadLogTimes:
    def _read(self, *entries, raw=None):
        text = raw if raw is not None else "\n".join(json.dumps(e) for e in entries)
        return read_log_times("pid", "production", _cron(), runner=lambda _cmd: text)

    def test_reads_railways_nanosecond_stamps(self):
        (stamp,) = self._read({"timestamp": "2027-01-02T05:02:19.204410351Z", "message": "x"})
        assert stamp == datetime(2027, 1, 2, 5, 2, 19, 204410, tzinfo=UTC)

    def test_asks_for_more_than_one_line_since_they_can_be_out_of_order(self):
        seen = []
        read_log_times("pid", "production", _cron(), runner=lambda cmd: seen.extend(cmd) or "")
        assert int(seen[seen.index("--lines") + 1]) > 1

    def test_an_empty_log_is_an_answer(self):
        assert self._read(raw="\n") == []

    @pytest.mark.parametrize("stamp", [None, "", "soon", "2027-01-02T05:02:19"])
    def test_a_line_with_no_readable_zoned_stamp_is_could_not_look(self, stamp):
        good = {"timestamp": "2027-01-02T05:02:19Z"}
        with pytest.raises(RailwayUnavailableError, match="no readable zoned timestamp for tidy"):
            self._read(good, {"timestamp": stamp, "message": "x"})

    def test_a_line_that_is_no_log_entry_is_could_not_look(self):
        with pytest.raises(RailwayUnavailableError, match="no readable zoned timestamp"):
            self._read(7)
        with pytest.raises(RailwayUnavailableError, match="unparseable"):
            self._read(raw="not json")


class TestReadScheduledProject:
    LISTED = json.dumps([{"id": "svc-1", "name": "tidy"}, {"id": "svc-2", "name": "web"}])

    def _read(self, *scheduled):
        answers = {"service": self.LISTED, "status": _status(*scheduled)}
        return read_scheduled_project("shop", "pid", "production", runner=lambda cmd: answers[cmd[1]])

    def test_each_state_carries_its_own_schedule(self):
        states = self._read(("svc-2", None), ("svc-1", "0 5 * * *"))
        assert [(s.name, s.schedule) for s in states] == [("tidy", "0 5 * * *"), ("web", "")]

    def test_a_service_nobody_said_was_scheduled_or_not_is_could_not_look(self):
        with pytest.raises(RailwayUnavailableError, match="whether shop/web is scheduled"):
            self._read(("svc-1", "0 5 * * *"))


def _swept(stamps, *states):
    return sweep(
        [PROJECT],
        reader=lambda *_: states or (_cron(),),
        deployments=lambda *_: (),
        log_times=stamps,
        now=NOW,
    )


def _fired(*_):
    return [_at("2027-01-02T05:02:00")]


def _stale(*_):
    return [_at("2027-01-01T05:02:00")]


class TestSweep:
    def test_every_scheduled_service_is_read_in_its_own_project_and_no_other_is(self):
        asked = []

        def _times(project_id, environment, state):
            asked.append((project_id, environment, state.name))
            return _fired()

        web = ServiceState("shop", "web", "SUCCESS", False, "dep-2", service_id="svc-2")
        report = _swept(_times, _cron(), web)
        assert asked == [("pid-1", "production", "tidy")]
        assert [(c.service, c.verdict) for c in report.crons] == [("tidy", CronVerdict.FIRED)]

    def test_a_job_stuck_running_is_judged_too(self):
        report = _swept(_stale, _cron("0 * * * *", stopped=False))
        assert [c.verdict for c in report.crons] == [CronVerdict.NOT_FIRED]

    def test_a_cron_never_deployed_does_not_hide_the_other_findings(self):
        def _times(_project, _environment, state):
            raise AssertionError(f"the log of {state.name} was asked for")

        web = ServiceState("shop", "web", "CRASHED", True, "dep-2")
        new = ServiceState("shop", "new", "", False, schedule="0 5 * * *")
        report = _swept(_times, web, new)
        assert [(s.name, s.health.value) for s in report.findings] == [
            ("web", "down"), ("new", "unknown"),
        ]  # fmt: skip

    def test_a_running_cron_with_no_deployment_named_is_still_could_not_look(self):
        with pytest.raises(RailwayUnavailableError, match="no deployment"):
            _swept(read_log_times, ServiceState("shop", "odd", "SUCCESS", True, schedule="0 5 * * *"))

    def test_the_sweeps_own_readers_judge_a_cron(self, tmp_path, monkeypatch):
        """No reader injected: a stand-in ``railway`` on PATH answers every call."""
        answers = {
            "service": json.dumps(
                [{"id": "svc-1", "name": "tidy", "status": "SUCCESS", "deploymentStopped": True,
                  "deploymentId": "dep-1"}]
            ),
            "status": _status(("svc-1", "0 5 * * *")),
            "deployment": "[]",
            "logs": json.dumps({"timestamp": "2027-01-01T05:02:00Z", "message": "x"}),
        }  # fmt: skip
        railway = tmp_path / "railway"
        railway.write_text(f"#!{sys.executable}\nimport sys\nprint({answers!r}[sys.argv[1]])\n")
        railway.chmod(0o755)
        monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
        report = sweep([PROJECT], now=NOW)
        assert [(c.service, c.verdict) for c in report.crons] == [("tidy", CronVerdict.NOT_FIRED)]

    def test_a_log_nobody_could_read_fails_the_sweep(self):
        def _blind(*_):
            raise RailwayUnavailableError("railway exited 1")

        with pytest.raises(RailwayUnavailableError, match="exited 1"):
            _swept(_blind)


class TestRender:
    def test_the_headline_counts_what_fired(self):
        text = render(_swept(_fired))
        assert text.startswith("All 1 service(s) accounted for")
        assert "1 cron(s) fired on schedule." in text

    def test_a_missed_run_is_a_finding_naming_service_schedule_and_age(self):
        text = render(_swept(_stale))
        assert text.startswith("1 finding(s) (1 service(s) checked")
        assert "0 cron(s) fired on schedule, 1 not fired):" in text
        assert (
            "  shop/tidy  NOT FIRED  (schedule 0 5 * * *, last due 2027-01-02 05:00 UTC, "
            "newest line 33.5 h old)"
        ) in text

    def test_an_empty_log_says_so(self):
        assert "no line in its log" in render(_swept(lambda *_: []))

    def test_a_cron_neither_fired_nor_missed_is_named_with_why(self):
        new = _cron(deployed=_at("2027-01-02T12:00:00"))
        text = render(_swept(lambda *_: [], new))
        assert text.startswith("All 1 service(s) accounted for")
        assert "0 cron(s) fired on schedule, 1 awaiting its first run." in text
        assert "Cron awaiting its first run: shop/tidy (schedule 0 5 * * *" in text

    def test_it_is_named_beside_a_finding_as_well(self):
        new = _cron(deployed=_at("2027-01-02T12:00:00"))
        text = render(_swept(lambda *_: [], new, ServiceState("shop", "web", "CRASHED", True)))
        assert text.startswith("1 finding(s)")
        assert "Cron awaiting its first run: shop/tidy" in text


def test_the_morning_brief_names_a_cron_that_did_not_fire():
    lines = liveness_urgent([PROJECT], sweeper=lambda _p: _swept(_stale))
    assert lines == (
        "Railway: shop / tidy cron did not fire (schedule 0 5 * * *, last due 2027-01-02 05:00 UTC, "
        "newest line 33.5 h old)",
    )


def _script():
    path = Path(__file__).resolve().parents[2] / "scripts" / "service_liveness.py"
    spec = importlib.util.spec_from_file_location("service_liveness", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(("schedule", "code"), [("0 5 * * *", 0), ("@daily", 1)])
def test_a_missed_run_is_measured_and_an_unreadable_schedule_is_not(
    schedule, code, monkeypatch, capsys
):
    script = _script()
    monkeypatch.setattr(script, "sweep", lambda _projects: _swept(_stale, _cron(schedule)))
    assert script.main([]) == code
    out = capsys.readouterr()
    assert ("NOT FIRED" in out.out) is (code == 0)
    assert ("could not read Railway" in out.err) is (code == 1)


# When a schedule was last due. 2027-01-02 is a Saturday; each time was worked out by hand.


def _last_due(expression: str, moment: str) -> str:
    due = parse(expression).last_due(datetime.fromisoformat(moment).replace(tzinfo=UTC))
    return due.strftime("%Y-%m-%d %H:%M")


@pytest.mark.parametrize(
    ("expression", "moment", "due"),
    [
        ("*/15 * * * *", "2027-01-02T14:14:59", "2027-01-02 14:00"),
        ("*/15 * * * *", "2027-01-02T14:15:00", "2027-01-02 14:15"),
        ("7 * * * *", "2027-01-02T14:06:59", "2027-01-02 13:07"),
        ("7 * * * *", "2027-01-02T00:03:00", "2027-01-01 23:07"),
        ("0 */6 * * *", "2027-01-02T17:59:00", "2027-01-02 12:00"),
        ("0 3,9,15,21 * * *", "2027-01-02T02:59:00", "2027-01-01 21:00"),
        ("0 3,9,15,21 * * *", "2027-01-02T14:00:00", "2027-01-02 09:00"),
        ("30 4 * * *", "2027-01-01T04:29:00", "2026-12-31 04:30"),
        ("0 7 * * 0", "2027-01-02T12:00:00", "2026-12-27 07:00"),
        ("0 7 * * 7", "2027-01-02T12:00:00", "2026-12-27 07:00"),
        ("0 7 * * 0", "2027-01-03T07:00:00", "2027-01-03 07:00"),
        ("0 14 * * 1", "2027-01-02T12:00:00", "2026-12-28 14:00"),
        ("0 9 * * 1-5", "2027-01-03T12:00:00", "2027-01-01 09:00"),
        ("0 9 * * 5-7", "2027-01-03T12:00:00", "2027-01-03 09:00"),
        ("0 8 1 * *", "2027-01-01T07:59:00", "2026-12-01 08:00"),
        ("0 8 31 * *", "2027-03-01T00:00:00", "2027-01-31 08:00"),
        ("0 0 29 2 *", "2027-01-02T00:00:00", "2024-02-29 00:00"),
        ("0 0 29 2 *", "2104-02-28T00:00:00", "2096-02-29 00:00"),
        ("10-40/15 * * * *", "2027-01-02T14:39:00", "2027-01-02 14:25"),
        ("0 0 1 */3 *", "2027-01-02T00:00:00", "2027-01-01 00:00"),
        ("0 0 1 */3 *", "2026-12-31T00:00:00", "2026-10-01 00:00"),
    ],
)
def test_the_last_due_minute(expression, moment, due):
    assert _last_due(expression, moment) == due


def test_a_day_of_the_month_and_a_day_of_the_week_are_due_on_either():
    """The 1st was a Friday and the 28th a Monday: each is due without the other."""
    assert _last_due("0 8 1 * 1", "2027-01-02T12:00:00") == "2027-01-01 08:00"
    assert _last_due("0 8 1 * 1", "2026-12-31T12:00:00") == "2026-12-28 08:00"


@pytest.mark.parametrize(
    ("expression", "due"), [("0 8 15 * *", "2026-12-15 08:00"), ("0 8 * * 3", "2026-12-30 08:00")]
)
def test_one_restricted_day_field_decides_alone(expression, due):
    assert _last_due(expression, "2027-01-02T12:00:00") == due


def test_a_moment_in_another_zone_is_read_in_utc():
    moment = datetime(2027, 1, 1, 23, 30, tzinfo=timezone(timedelta(hours=-5)))
    assert parse("0 4 * * *").last_due(moment) == datetime(2027, 1, 2, 4, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "expression",
    [
        "", "* * * *", "0 0 * * * *", "@daily", "0 9 * * MON", "0 0 1 JAN *", "0 0 L * *",
        "60 * * * *", "* 24 * * *", "0 0 0 * *", "0 0 32 * *", "0 0 * 13 *", "0 0 * 0 *",
        "0 0 * * 8", "5/10 * * * *", "*/0 * * * *", "40-10 * * * *", "1,,2 * * * *",
        "*,5 * * * *", "-5 * * * *", "0 0 ? * 1", "\u0665 * * * *",
        "0 0 */2 * 1", "0 0 1 * */2",
    ],
)  # fmt: skip
def test_an_expression_not_fully_understood_is_refused(expression):
    with pytest.raises(ScheduleError):
        parse(expression)


def test_a_date_that_never_comes_is_refused():
    with pytest.raises(ScheduleError, match="does not exist"):
        _last_due("0 0 30 2 *", "2027-01-02T00:00:00")
