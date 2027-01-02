# ABOUTME: Tests for the cron arithmetic — the last due time of every schedule shape, and refusals.
# ABOUTME: 2027-01-02 is a Saturday; every due time here was worked out by hand from a calendar.

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from oversteward.liveness.schedule import ScheduleError, parse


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
