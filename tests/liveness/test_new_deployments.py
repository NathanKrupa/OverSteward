# ABOUTME: A deployment newer than the serving one is judged too: failed is down, building is in flight.
# ABOUTME: Every reader is injected; nothing here calls Railway.

"""OS#430: `railway service list` answers for the deployment that is serving.

A promote whose build failed leaves the previous deployment serving, so the
sweep called the estate healthy while production ran the old commit.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from oversteward.brief.compose import liveness_urgent
from oversteward.liveness.check import ProjectRef, crash_line, sweep
from oversteward.liveness.client import RailwayUnavailableError, read_deployments, read_project
from oversteward.liveness.models import Deployment, Health, Heartbeat, ServiceState
from oversteward.liveness.render import render

GS = ProjectRef(name="grantspider", project_id="pid-1")
OLD, NEW = "old0000aaaa", "new1111bbbb"
SERVING = ServiceState("grantspider", "embedding", "SUCCESS", False, "dep-old", service_id="svc-1")


def _deployment(status: str, *, id: str = "dep-new", commit: str = NEW) -> Deployment:
    return Deployment(id=id, status=status, commit=commit)


OLDER = _deployment("SUCCESS", id="dep-old", commit=OLD)


def _unscheduled(*_):
    return {"": "", "svc-1": ""}


def _swept(*deployments: Deployment, state: ServiceState = SERVING, project=GS, **kwargs):
    return sweep(
        [project],
        reader=lambda *_: (state,),
        deployments=lambda _pid, _env, _state: deployments,
        schedules=_unscheduled,
        **kwargs,
    )


def _health(*deployments: Deployment, state: ServiceState = SERVING) -> Health:
    return _swept(*deployments, state=state).states[0].health


class TestWhatTheNewestDeploymentMeans:
    @pytest.mark.parametrize("status", ["FAILED", "CRASHED"])
    def test_a_failed_new_deployment_is_down_while_the_old_one_serves(self, status):
        """The issue's negative fixture."""
        report = _swept(_deployment(status), OLDER)
        assert report.states[0].health is Health.DOWN
        assert [s.name for s in report.findings] == ["embedding"]

    @pytest.mark.parametrize(
        "status", ["BUILDING", "DEPLOYING", "INITIALIZING", "QUEUED", "WAITING", "NEEDS_APPROVAL"]
    )
    def test_a_new_deployment_on_its_way_is_in_flight_and_no_finding(self, status):
        report = _swept(_deployment(status), OLDER)
        assert report.states[0].health is Health.IN_FLIGHT
        assert report.findings == ()

    @pytest.mark.parametrize("status", ["SUCCESS", "SLEEPING"])
    def test_a_new_deployment_that_came_up_leaves_the_service_running(self, status):
        """The service list was read a moment before the traffic moved."""
        assert _health(_deployment(status), OLDER) is Health.RUNNING

    def test_a_status_nobody_has_seen_is_unknown_not_healthy(self):
        assert _health(_deployment("PONDERING"), OLDER) is Health.UNKNOWN

    @pytest.mark.parametrize("status", ["SKIPPED", "REMOVED", "REMOVING"])
    def test_a_deployment_set_aside_does_not_hide_the_failure_behind_it(self, status):
        assert _health(_deployment(status, id="dep-3"), _deployment("FAILED"), OLDER) is Health.DOWN
        assert _health(_deployment(status, id="dep-3"), OLDER) is Health.RUNNING

    def test_a_failure_older_than_the_serving_deployment_is_history(self):
        report = _swept(OLDER, _deployment("FAILED", id="dep-0"))
        assert report.states[0].health is Health.RUNNING
        assert report.states[0].newest is None

    def test_the_newest_decides_when_several_are_newer(self):
        """A failed build followed by a retry is a retry in flight."""
        assert _health(_deployment("BUILDING", id="dep-3"), _deployment("FAILED"), OLDER) is Health.IN_FLIGHT

    @pytest.mark.parametrize(
        ("status", "health"), [("CRASHED", Health.DOWN), ("MYSTERY", Health.UNKNOWN)]
    )
    def test_a_service_that_is_down_stays_down_while_its_fix_builds(self, status, health):
        state = ServiceState("grantspider", "embedding", status, False, "dep-old")
        assert _health(_deployment("BUILDING"), OLDER, state=state) is health

    def test_a_completed_one_shot_stays_completed(self):
        state = ServiceState("grantspider", "cron", "SUCCESS", True, "dep-old")
        assert _health(OLDER, state=state) is Health.COMPLETED
        assert _health(state=state) is Health.COMPLETED
        assert _health(_deployment("SUCCESS"), OLDER, state=state) is Health.COMPLETED


class TestSweep:
    def test_each_service_is_asked_about_in_its_own_project(self):
        asked = []
        states = {"gs": ("a", "b"), "ag": ("c",)}

        def _deployments(pid, env, state):
            asked.append((pid, env, state.name))
            return [_deployment("FAILED", id=f"new-{state.name}")] if state.name == "b" else []

        report = sweep(
            [ProjectRef("gs", "pid-1"), ProjectRef("ag", "pid-2", "staging")],
            reader=lambda name, *_: tuple(
                ServiceState(name, s, "SUCCESS", False, f"dep-{s}") for s in states[name]
            ),
            deployments=_deployments,
            schedules=_unscheduled,
        )
        assert sorted(asked) == [
            ("pid-1", "production", "a"), ("pid-1", "production", "b"), ("pid-2", "staging", "c"),
        ]  # fmt: skip
        assert [(s.name, s.health) for s in report.states] == [
            ("a", Health.RUNNING), ("b", Health.DOWN), ("c", Health.RUNNING),
        ]  # fmt: skip

    def test_deployments_nobody_could_read_fail_the_sweep(self):
        def _blind(*_):
            raise RailwayUnavailableError("railway exited 1")

        with pytest.raises(RailwayUnavailableError):
            sweep([GS], reader=lambda *_: (SERVING,), deployments=_blind, schedules=_unscheduled)

    def test_a_failed_build_does_not_make_a_young_heartbeat_overdue(self):
        """The cron still serves and awaits its first run; the build is its own finding."""
        now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
        beat = Heartbeat("embedding", "send-cap run ", max_age_hours=26)
        young = ServiceState(
            "grantspider", "embedding", "SUCCESS", True, "dep-old", now - timedelta(hours=1)
        )
        report = _swept(
            _deployment("FAILED"), OLDER, state=young, now=now,
            project=ProjectRef("grantspider", "pid-1", heartbeats=(beat,)),
            log_reader=lambda *_: [],
        )  # fmt: skip
        assert report.heartbeat_findings == ()
        assert len(report.findings) == 1


class TestReadDeployments:
    def _read(self, payload: str, state: ServiceState = SERVING, seen: list | None = None):
        def _runner(cmd):
            if seen is not None:
                seen.extend(cmd)
            return payload

        return read_deployments("pid-1", "staging", state, runner=_runner)

    def test_maps_the_payload_and_asks_for_that_service(self):
        seen: list[str] = []
        rows = [
            {"id": "d2", "status": "FAILED", "meta": {"commitHash": NEW, "commitMessage": "x"}},
            {"id": "d1", "status": "SUCCESS", "meta": None},
        ]
        assert self._read(json.dumps(rows), seen=seen) == (
            Deployment("d2", "FAILED", NEW), Deployment("d1", "SUCCESS", ""),
        )  # fmt: skip
        assert seen[:4] == ["railway", "deployment", "list", "--json"]
        for flag, value in {
            "--project": "pid-1", "--environment": "staging", "--service": "svc-1",
            "--limit": "20",
        }.items():  # fmt: skip
            assert seen[seen.index(flag) + 1] == value

    def test_a_service_without_an_id_is_asked_for_by_name(self):
        seen: list[str] = []
        self._read("[]", ServiceState("grantspider", "cron", "SUCCESS", True), seen)
        assert seen[seen.index("--service") + 1] == "cron"

    @pytest.mark.parametrize("payload", ["not json", '{"error": "x"}', '["d1"]'])
    def test_an_answer_that_is_no_list_of_deployments_is_unavailable(self, payload):
        with pytest.raises(RailwayUnavailableError, match="embedding"):
            self._read(payload)

    def test_the_service_id_is_carried_from_the_service_list(self):
        payload = json.dumps([{"id": "svc-9", "name": "web", "status": "SUCCESS"}])
        (state,) = read_project("gs", "pid", "production", runner=lambda _cmd: payload)
        assert state.service_id == "svc-9"


class TestWhatIsPrinted:
    def test_a_clean_sweep_says_which_commit_is_serving(self):
        text = render(_swept(OLDER))
        assert text.startswith("All 1 service(s) accounted for — 1 running")
        assert "Serving: grantspider old0000a (1)." in text

    def test_services_split_between_commits_or_without_one_are_counted_apart(self):
        commits = {"a": OLD, "b": OLD, "c": NEW, "db": ""}
        report = sweep(
            [GS],
            reader=lambda *_: tuple(ServiceState("grantspider", n, "SUCCESS", False, n) for n in commits),
            deployments=lambda _p, _e, s: (_deployment("SUCCESS", id=s.name, commit=commits[s.name]),),
            schedules=_unscheduled,
        )
        assert "Serving: grantspider old0000a (2), new1111b (1), no commit (1)." in render(report)

    def test_a_serving_deployment_the_list_does_not_hold_is_not_called_commitless(self):
        assert "Serving: grantspider unlisted (1)." in render(_swept(_deployment("REMOVED")))

    def test_a_deployment_in_flight_is_named_with_its_commit(self):
        text = render(_swept(_deployment("BUILDING"), OLDER))
        assert "In flight: grantspider/embedding (BUILDING new1111b)." in text

    def test_a_first_deployment_still_coming_up_is_named_with_its_own_commit(self):
        state = ServiceState("grantspider", "embedding", "DEPLOYING", False, "dep-old")
        text = render(_swept(_deployment("DEPLOYING", id="dep-old", commit=OLD), state=state))
        assert "In flight: grantspider/embedding (DEPLOYING old0000a)." in text

    def test_each_project_is_shown_only_the_commits_its_own_services_serve(self):
        commits = {"gs": OLD, "ag": NEW}
        report = sweep(
            [ProjectRef("gs", "pid-1"), ProjectRef("ag", "pid-2")],
            reader=lambda name, *_: (ServiceState(name, "web", "SUCCESS", False, "dep"),),
            deployments=lambda _p, _e, s: (_deployment("SUCCESS", id="dep", commit=commits[s.project]),),
            schedules=_unscheduled,
        )
        assert "Serving: gs old0000a (1); ag new1111b (1)." in render(report)

    def test_the_finding_names_the_failed_commit_and_the_one_still_serving(self):
        text = render(_swept(_deployment("FAILED"), OLDER))
        assert (
            "grantspider/embedding  DOWN  (new deployment FAILED at new1111b; "
            "old0000a still serves, status=SUCCESS)"
        ) in text
        assert "Serving: grantspider old0000a (1)." in text


class TestTheMorningBrief:
    def _lines(self, **kwargs):
        return liveness_urgent([GS], sweeper=lambda _p: _swept(_deployment("FAILED"), OLDER), **kwargs)

    def test_the_brief_names_the_failed_deployment_not_the_serving_status(self):
        assert self._lines() == (
            "Railway: grantspider / embedding is FAILED (a new deployment; the previous one still serves)",
        )

    def test_the_crash_line_comes_from_the_deployment_that_failed(self):
        asked = []
        state = _swept(_deployment("FAILED"), OLDER).states[0]
        crash_line(GS, state, reader=lambda _p, _e, s: asked.append(s.deployment_id) or "boom")
        crash_line(GS, SERVING, reader=lambda _p, _e, s: asked.append(s.deployment_id) or "boom")
        assert asked == ["dep-new", "dep-old"]
