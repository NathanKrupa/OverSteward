# ABOUTME: A disabled cron monitor is named as an unwatched job, and what it explains does not turn the sweep red.
# ABOUTME: Runs the CLI over a canned Sentry wire; every slug, count and date is synthetic.

from __future__ import annotations

import urllib.error
from pathlib import Path

import pytest

from oversteward.sentry.triage import TriageStore

from .fakes import AG, AG_1, GS
from .test_sentry_triage_cli import SWEEP, _load_cli
from .wire import (
    ACCEPTED,
    BACKOFF,
    MONITOR_OVER_QUOTA,
    OVER_QUOTA,
    UNKNOWN_MONITOR,
    SentryWire,
    issue_row,
    monitor_row,
    stats_body,
)

HEALTHY = {ACCEPTED: (5, 5, 5, 5)}
NIGHTLY = monitor_row("nightly-mail")
FOUR_A_DAY = {UNKNOWN_MONITOR: (4, 4, 4, 4)}
FORBIDDEN = urllib.error.HTTPError("https://sentry.io", 403, "Forbidden", {}, None)


@pytest.fixture(scope="module")
def cli():
    return _load_cli()


@pytest.fixture
def run(cli, tmp_path: Path, capsys):
    """Sweep one wire; returns ``(exit code, stdout)``. ``check_ins`` are the organization's."""

    def _run(check_ins, *, monitors=(NIGHTLY,), by_project=None, errors=HEALTHY, days=None):
        stats = stats_body(errors, {**HEALTHY, **check_ins})
        if days:
            stats["intervals"] = days
        project_stats = {
            slug: rows if isinstance(rows, Exception) else stats_body(None, rows)
            for slug, rows in (by_project or {}).items()
        }
        wire = SentryWire([[issue_row(AG_1)]], stats, monitors=monitors, project_stats=project_stats)
        store = TriageStore(tmp_path / "ledger.jsonl", tmp_path / "pending.json")
        code = cli.main(SWEEP, client_factory=wire.client, store=store)
        captured = capsys.readouterr()
        assert captured.err == ""
        assert AG_1 in captured.out
        return code, captured.out

    return _run


def _line(out: str, start: str) -> str:
    [line] = [line for line in out.splitlines() if line.startswith(start)]
    return line


# --- what a disabled monitor explains ---------------------------------------


def test_refusals_a_disabled_monitor_explains_leave_the_sweep_green(run) -> None:
    code, out = run(FOUR_A_DAY, by_project={AG: FOUR_A_DAY})

    assert code == 0
    assert "aigranthelper/nightly-mail" in _line(out, "UNWATCHED")
    check_ins = _line(out, "Sentry cron check-ins")
    assert "none refused since 2026-03-01" in check_ins
    assert "Not counted: 16 " in check_ins
    assert "Not counted" not in _line(out, "Sentry errors")


def test_a_disabled_monitor_is_named_even_when_nothing_was_sent_to_it(run) -> None:
    monitors = [monitor_row("weekly-count", project=GS), NIGHTLY, monitor_row("hourly-map", "active")]
    code, out = run({}, monitors=monitors)

    assert code == 0
    unwatched = _line(out, "UNWATCHED")
    assert "2 cron monitor(s)" in unwatched
    assert "aigranthelper/nightly-mail, python/weekly-count" in unwatched
    assert "hourly-map" not in out
    assert "Not counted" not in out


def test_no_disabled_monitor_prints_no_unwatched_line(run) -> None:
    code, out = run({}, monitors=[monitor_row("hourly-map", "active")])

    assert code == 0
    assert "UNWATCHED" not in out


def test_two_disabled_monitors_in_one_project_explain_its_refusals_once(run) -> None:
    monitors = [NIGHTLY, monitor_row("weekly-count")]
    code, out = run({UNKNOWN_MONITOR: (6, 6, 6, 6)}, monitors=monitors, by_project={AG: FOUR_A_DAY})

    assert code == 1
    assert "8 refused" in out.splitlines()[0]


# --- what it does not -------------------------------------------------------


def test_refusals_with_no_disabled_monitor_anywhere_still_exit_one(run) -> None:
    code, out = run(FOUR_A_DAY, monitors=[monitor_row("nightly-mail", "active")], by_project={AG: FOUR_A_DAY})

    assert code == 1
    assert "16 invalid_monitor" in out.splitlines()[0]


def test_a_disabled_monitor_in_another_project_explains_nothing(run) -> None:
    code, out = run(FOUR_A_DAY, by_project={GS: FOUR_A_DAY})

    assert code == 1
    first = out.splitlines()[0]
    assert "REFUSED some cron check-ins: 16 refused" in first
    assert "Not counted" not in first


def test_only_the_explained_part_is_discounted(run) -> None:
    code, out = run({UNKNOWN_MONITOR: (4, 4, 4, 7)}, by_project={AG: FOUR_A_DAY})

    assert code == 1
    first = out.splitlines()[0]
    assert "3 refused from 2026-03-04 to 2026-03-04 (3 invalid_monitor)" in first
    assert "Not counted: 16 " in first


@pytest.mark.parametrize("refusal", [MONITOR_OVER_QUOTA, ("invalid", "too_many_environments")])
def test_a_check_in_refused_for_another_reason_still_exits_one(run, refusal) -> None:
    rows = {**FOUR_A_DAY, refusal: (1, 1, 1, 1)}
    code, out = run(rows, by_project={AG: rows})

    assert code == 1
    assert f"4 refused from 2026-03-01 to 2026-03-04 (4 {refusal[1]})" in out.splitlines()[0]


@pytest.mark.parametrize("refusal", [OVER_QUOTA, BACKOFF])
def test_errors_refused_beside_an_explained_monitor_still_exit_one(run, refusal) -> None:
    errors = {ACCEPTED: (5, 0, 0, 0), refusal: (0, 4, 4, 4)}
    code, out = run(FOUR_A_DAY, by_project={AG: FOUR_A_DAY}, errors=errors)

    assert code == 1
    assert "REFUSING errors" in out.splitlines()[0]
    assert "12 refused" in out.splitlines()[0]


# --- the two counts are read at different moments ---------------------------


def test_explained_refusals_are_matched_by_date_when_the_window_moves_on(run) -> None:
    """Read just before midnight UTC, the project's window is one day behind the organization's."""
    days = [f"2026-03-0{n}T00:00:00Z" for n in (2, 3, 4, 5)]
    code, out = run(
        {UNKNOWN_MONITOR: (9, 0, 0, 0)}, by_project={AG: {UNKNOWN_MONITOR: (0, 9, 0, 0)}}, days=days
    )

    assert code == 0
    assert "Not counted: 9 " in _line(out, "Sentry cron check-ins")


def test_an_organization_count_behind_the_projects_own_is_not_a_refusal(run) -> None:
    code, out = run({UNKNOWN_MONITOR: (4, 4, 4, 3)}, by_project={AG: FOUR_A_DAY})

    assert code == 0
    assert "Not counted: 15 " in _line(out, "Sentry cron check-ins")


# --- could not look ---------------------------------------------------------


@pytest.mark.parametrize(
    "monitors",
    [
        FORBIDDEN,
        {"detail": "nope"},
        ["not a monitor"],
        [{**NIGHTLY, "status": None}],
        [{key: value for key, value in NIGHTLY.items() if key != "status"}],
        [{**NIGHTLY, "slug": ""}],
        [{**NIGHTLY, "project": {"slug": AG}}],
        [{**NIGHTLY, "project": None}],
    ],
    ids=["403", "not a list", "a string", "null status", "no status", "no slug", "no project id", "no project"],
)
def test_a_monitor_list_that_cannot_be_read_is_could_not_look(run, monitors) -> None:
    code, out = run({}, monitors=monitors)

    assert code == 1
    assert out.splitlines()[0].startswith("COULD NOT LOOK at which cron monitors are disabled")
    assert "none refused since 2026-03-01" in _line(out, "Sentry cron check-ins")


def test_unread_monitors_explain_no_refusal(run) -> None:
    code, out = run(FOUR_A_DAY, monitors=FORBIDDEN, by_project={AG: FOUR_A_DAY})

    assert code == 1
    assert "16 invalid_monitor" in out


def test_a_projects_own_counts_that_cannot_be_read_are_could_not_look(run) -> None:
    code, out = run({}, by_project={AG: FORBIDDEN})

    assert code == 1
    assert out.splitlines()[0].startswith("COULD NOT LOOK at what Sentry refused")
    assert "aigranthelper/nightly-mail" in _line(out, "UNWATCHED")
