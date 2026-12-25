"""Tests of the times your messages show: the clock's twelve hours, and the day."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from lamplighter.core.shown_time import clock_time, day_and_time, time_seen_on

# 13 hours and 45 minutes ahead of UTC in November.
ZONE = ZoneInfo("Pacific/Chatham")


@pytest.mark.parametrize(
    ("hour", "minute", "shown"),
    [
        (0, 0, "12:00 AM"),
        (0, 5, "12:05 AM"),
        (9, 0, "9:00 AM"),
        (11, 59, "11:59 AM"),
        (12, 0, "12:00 PM"),
        (13, 5, "1:05 PM"),
        (23, 59, "11:59 PM"),
    ],
)
def test_a_time_is_shown_on_a_clock_of_twelve_hours(
    hour: int, minute: int, shown: str
) -> None:
    at = datetime(2026, 11, 26, hour, minute, tzinfo=UTC)
    assert clock_time(at, ZoneInfo("UTC")) == shown


def test_a_time_and_its_day_are_the_zones_own() -> None:
    at = datetime(2026, 11, 30, 20, 0, tzinfo=UTC)
    assert clock_time(at, ZONE) == "9:45 AM"
    assert day_and_time(at, ZONE) == "Dec 1, 9:45 AM"


def test_a_time_today_has_no_day_and_one_on_any_other_day_does() -> None:
    today = date(2026, 11, 27)
    at = datetime(2026, 11, 26, 20, 0, tzinfo=UTC)
    assert time_seen_on(today, at, ZONE) == "9:45 AM"
    before = datetime(2026, 11, 26, 10, 0, tzinfo=UTC)
    assert time_seen_on(today, before, ZONE) == "Nov 26, 11:45 PM"
    after = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
    assert time_seen_on(today, after, ZONE) == "Nov 28, 1:45 AM"
