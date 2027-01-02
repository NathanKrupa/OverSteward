# ABOUTME: Pure cron arithmetic for the liveness sweep — the last time a schedule was due, in UTC.
# ABOUTME: Refuses any expression it does not fully understand, rather than guessing a due time.

"""When a five-field cron schedule was last due.

Railway runs cron schedules in UTC. What is understood is what every cron agrees on:
numbers, ranges, lists, and steps over ``*`` or a range, with 0 and 7 both Sunday, and
the day rule that a schedule naming a day of the month **and** a day of the week is due
on either. Everything else raises :class:`ScheduleError`: names (``MON``), ``@daily``,
``L``, ``5/10``, and a stepped star in one day field while the other is restricted,
which crons read differently (some as "either", some as "both").
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

_FIELD_COUNT = 5
_PART = re.compile(r"(?:(?P<star>\*)|(?P<low>[0-9]+)(?:-(?P<high>[0-9]+))?)(?:/(?P<step>[0-9]+))?")

#: The longest gap between two dates a month and day can name: 29 February, across 2100.
_LONGEST_GAP_DAYS = 8 * 366


class ScheduleError(ValueError):
    """A cron expression this module does not fully understand."""


@dataclass(frozen=True, slots=True)
class Schedule:
    """A parsed schedule; ``days_of_week`` counts from Sunday as 0."""

    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    days_of_week: frozenset[int]
    #: Both day fields are restricted, so a date that matches either is due.
    either_day: bool

    def last_due(self, moment: datetime) -> datetime:
        """The latest due minute at or before ``moment``, an aware time."""
        moment = moment.astimezone(UTC)
        for back in range(_LONGEST_GAP_DAYS + 1):
            day = moment.date() - timedelta(days=back)
            if not self._runs_on(day):
                continue
            for hour in sorted(self.hours, reverse=True):
                for minute in sorted(self.minutes, reverse=True):
                    due = datetime.combine(day, time(hour, minute), UTC)
                    if due <= moment:
                        return due
        raise ScheduleError("the schedule names a date that does not exist")

    def _runs_on(self, day: date) -> bool:
        if day.month not in self.months:
            return False
        matches = (day.day in self.days, day.isoweekday() % 7 in self.days_of_week)
        return any(matches) if self.either_day else all(matches)


def parse(expression: str) -> Schedule:
    """``expression`` as a :class:`Schedule`; raises :class:`ScheduleError` on any doubt."""
    fields = expression.split()
    if len(fields) != _FIELD_COUNT:
        raise ScheduleError(f"schedule {expression!r} does not have {_FIELD_COUNT} fields")
    minute, hour, day, month, weekday = fields
    restricted = day != "*" and weekday != "*"
    if restricted and "*" in day + weekday:
        raise ScheduleError(f"schedule {expression!r} steps one day field and restricts the other")
    return Schedule(
        minutes=_values(minute, 0, 59),
        hours=_values(hour, 0, 23),
        days=_values(day, 1, 31),
        months=_values(month, 1, 12),
        days_of_week=frozenset(value % 7 for value in _values(weekday, 0, 7)),
        either_day=restricted,
    )


def _values(field: str, lowest: int, highest: int) -> frozenset[int]:
    parts = field.split(",")
    if len(parts) > 1 and "*" in field:
        raise ScheduleError(f"cron field {field!r} lists a star among other values")
    return frozenset(value for part in parts for value in _part(part, lowest, highest))


def _part(part: str, lowest: int, highest: int) -> range:
    match = _PART.fullmatch(part)
    if match is None:
        raise ScheduleError(f"cron field {part!r} is not understood")
    step = int(match["step"] or 1)
    low = lowest if match["star"] else int(match["low"])
    high = highest if match["star"] else int(match["high"] or match["low"])
    single = not match["star"] and match["high"] is None
    if step < 1 or not lowest <= low <= high <= highest or (single and match["step"]):
        raise ScheduleError(f"cron field {part!r} is not understood")
    return range(low, high + 1, step)


__all__ = ["Schedule", "ScheduleError", "parse"]
