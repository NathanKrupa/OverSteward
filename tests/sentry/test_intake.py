# ABOUTME: The sweep is not clean while Sentry refuses events: an error it never stored is in no queue.
# ABOUTME: Runs the CLI over a canned Sentry wire, so each case is judged by its output and exit code.

from __future__ import annotations

import urllib.error
from pathlib import Path

import pytest

from oversteward.sentry.triage import TriageStore

from .fakes import AG_1
from .test_sentry_triage_cli import CLEAN_LINE, SWEEP, _load_cli
from .wire import (
    ACCEPTED,
    BACKOFF,
    MONITOR_OVER_QUOTA,
    OVER_QUOTA,
    UNKNOWN_MONITOR,
    SentryWire,
    issue_row,
    stats_body,
)

HEALTHY = {ACCEPTED: (5, 5, 5, 5)}
REFUSALS = [
    OVER_QUOTA,
    BACKOFF,
    ("rate_limited", "key_quota"),
    ("abuse", "none"),
    ("an outcome Sentry adds later", "none"),
]
EXHAUSTED = {ACCEPTED: (9, 4, 0, 0), OVER_QUOTA: (50, 2, 30, 40), BACKOFF: (0, 1000, 2000, 3000)}


@pytest.fixture(scope="module")
def cli():
    return _load_cli()


@pytest.fixture
def run(cli, tmp_path: Path, capsys):
    """Sweep one wire; returns ``(exit code, stdout, store)``."""

    def _run(stats, pages=None):
        store = TriageStore(tmp_path / "ledger.jsonl", tmp_path / "pending.json")
        wire = SentryWire(pages, stats)
        code = cli.main(SWEEP, client_factory=wire.client, store=store)
        captured = capsys.readouterr()
        assert captured.err == ""
        return code, captured.out, store

    return _run


# --- refusing ---------------------------------------------------------------


def test_a_spent_quota_is_said_first_and_the_queue_still_prints(run) -> None:
    code, out, store = run(stats_body(EXHAUSTED, HEALTHY), [[issue_row(AG_1)]])

    assert code == 1
    first = out.splitlines()[0]
    assert "REFUSING errors" in first
    assert "last accepted 2026-03-02" in first
    assert "6,072 refused since" in first
    assert "(6,000 ratelimit_backoff, 72 error_usage_exceeded)" in first
    assert AG_1 in out
    assert list(store.pending()) == [AG_1]


def test_an_empty_queue_under_refusal_is_never_the_clean_line(run) -> None:
    code, out, _ = run(stats_body(EXHAUSTED, HEALTHY))

    assert code == 1
    assert CLEAN_LINE not in out


def test_nothing_accepted_in_the_whole_window_names_the_window(run) -> None:
    code, out, _ = run(stats_body({OVER_QUOTA: (1, 1, 1, 1)}, HEALTHY))

    assert code == 1
    assert "none accepted since at least 2026-03-01" in out.splitlines()[0]
    assert "4 refused" in out.splitlines()[0]


def test_a_quiet_spell_after_a_refusal_does_not_clear_it(run) -> None:
    code, out, _ = run(stats_body({ACCEPTED: (3, 0, 0, 0), OVER_QUOTA: (0, 7, 0, 0)}, HEALTHY))

    assert code == 1
    assert "REFUSING errors" in out.splitlines()[0]


@pytest.mark.parametrize("refusal", REFUSALS)
def test_each_way_sentry_turns_an_error_away_counts(run, refusal) -> None:
    code, out, _ = run(stats_body({ACCEPTED: (3, 0, 0, 0), refusal: (0, 0, 0, 7)}, HEALTHY))

    assert code == 1
    assert "7 refused since" in out.splitlines()[0]


@pytest.mark.parametrize(
    "loss",
    [
        ("client_discard", "sample_rate"),
        ("client_discard", "before_send"),
        ("client_discard", "network_error"),
        ("client_discard", "send_error"),
        ("filtered", "browser-extensions"),
        ("invalid", "too_large:event"),
    ],
)
def test_an_event_lost_for_another_reason_is_not_a_refusal(run, loss) -> None:
    code, out, _ = run(stats_body({ACCEPTED: (3, 0, 0, 0), loss: (0, 7, 7, 7)}, HEALTHY))

    assert code == 0
    assert "refus" not in out.replace("none refused", "")
    assert CLEAN_LINE in out


# --- partly refused ---------------------------------------------------------


@pytest.mark.parametrize(
    "refused", [(0, 0, 0, 7), (0, 0, 7, 0)], ids=["today", "yesterday, seen just after midnight"]
)
def test_a_partly_refused_period_is_reported_and_exits_one(run, refused) -> None:
    code, out, _ = run(stats_body({ACCEPTED: (5, 5, 5, 5), OVER_QUOTA: refused}, HEALTHY))

    assert code == 1
    first = out.splitlines()[0]
    assert "REFUSED some errors" in first
    assert "7 refused" in first
    assert CLEAN_LINE not in out


def test_a_quota_spent_partway_through_a_day_is_not_over_until_something_is_accepted_later(run) -> None:
    """The counts of one day cannot say which came last, and the quiet days after it say nothing."""
    code, out, _ = run(stats_body({ACCEPTED: (5, 5, 0, 0), OVER_QUOTA: (0, 900, 0, 0)}, HEALTHY))

    assert code == 1
    assert "REFUSED some errors" in out.splitlines()[0]
    assert "accepting again" not in out
    assert CLEAN_LINE not in out


def test_a_refusal_over_for_a_full_day_is_reported_and_exits_zero(run) -> None:
    code, out, _ = run(stats_body({ACCEPTED: (5, 0, 5, 5), OVER_QUOTA: (3, 4, 0, 0)}, HEALTHY))

    assert code == 0
    first = out.splitlines()[0]
    assert "7 refused from 2026-03-01 to 2026-03-02" in first
    assert "accepting again" in first
    assert CLEAN_LINE in out


# --- not an alarm -----------------------------------------------------------


def test_a_quiet_period_is_not_an_alarm(run) -> None:
    code, out, _ = run(stats_body())

    assert code == 0
    assert "none accepted and none refused since 2026-03-01" in out.splitlines()[0]
    assert CLEAN_LINE in out


def test_a_healthy_sweep_names_what_it_checked(run) -> None:
    code, out, _ = run(stats_body(HEALTHY, HEALTHY))

    assert code == 0
    assert out.splitlines()[:2] == [
        "Sentry errors: last accepted 2026-03-04, none refused since 2026-03-01.",
        "Sentry cron check-ins: last accepted 2026-03-04, none refused since 2026-03-01.",
    ]


# --- cron check-ins ---------------------------------------------------------


@pytest.mark.parametrize("refusal", [MONITOR_OVER_QUOTA, UNKNOWN_MONITOR])
def test_refused_check_ins_are_reported_beside_healthy_errors(run, refusal) -> None:
    code, out, _ = run(stats_body(HEALTHY, {ACCEPTED: (2, 2, 2, 2), refusal: (4, 4, 4, 4)}))

    assert code == 1
    first = out.splitlines()[0]
    assert "REFUSED some cron check-ins" in first
    assert f"16 {refusal[1]}" in first
    assert CLEAN_LINE not in out


def test_a_refusal_going_on_is_said_before_one_that_is_over(run) -> None:
    over = {ACCEPTED: (5, 5, 5, 5), OVER_QUOTA: (3, 0, 0, 0)}
    code, out, _ = run(stats_body(over, {MONITOR_OVER_QUOTA: (4, 4, 4, 4)}))

    assert code == 1
    assert "REFUSING cron check-ins" in out.splitlines()[0]
    assert "accepting again" in out.splitlines()[1]


def test_a_refusal_that_is_over_is_said_before_a_category_never_refused(run) -> None:
    over = {ACCEPTED: (5, 5, 5, 5), UNKNOWN_MONITOR: (3, 0, 0, 0)}
    code, out, _ = run(stats_body(HEALTHY, over))

    assert code == 0
    assert out.splitlines()[0].startswith("Sentry cron check-ins: 3 refused")


# --- the stats themselves cannot be read ------------------------------------


def _damaged(**changes) -> dict:
    return {**stats_body(HEALTHY, HEALTHY), **changes}


def _group(**changes) -> dict:
    good = stats_body(HEALTHY)["groups"][0]
    return _damaged(groups=[{**good, **changes}])


@pytest.mark.parametrize(
    "stats",
    [
        urllib.error.HTTPError("https://sentry.io", 403, "Forbidden", {}, None),
        [],
        {"detail": "no such field"},
        _damaged(intervals=[]),
        {"intervals": [], "groups": []},
        _damaged(groups=None),
        _group(series={"sum(quantity)": [5]}),
        _group(series={}),
        _group(series={"sum(quantity)": [1, 1, None, 1]}),
        _group(by={"outcome": "accepted", "reason": "none"}),
        _damaged(groups=["not a group"]),
    ],
    ids=["403", "a list", "no intervals", "empty intervals", "nothing at all", "no groups", "short series",
         "no series", "a null count", "no category", "a string group"],
)
def test_stats_that_cannot_be_read_are_could_not_look(run, stats) -> None:
    code, out, store = run(stats, [[issue_row(AG_1)]])

    assert code == 1
    assert out.splitlines()[0].startswith("COULD NOT LOOK at what Sentry refused")
    assert AG_1 in out
    assert list(store.pending()) == [AG_1]


def test_unreadable_stats_over_an_empty_queue_are_not_the_clean_line(run) -> None:
    code, out, _ = run([])

    assert code == 1
    assert CLEAN_LINE not in out
