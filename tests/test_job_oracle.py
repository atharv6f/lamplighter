"""The minute-by-minute oracle of a job's times, and the scheduler checked by it."""

import random
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from lamplighter.core.schedule import occurrences
from lamplighter.ports import WEEKDAYS, ScheduledJob
from tests.job_oracle import due_times
from tests.schedule_kit import job, utc

NEW_YORK = "America/New_York"


def test_a_time_the_clocks_jump_over_is_the_first_minute_after_the_jump() -> None:
    # 8 March 2026: New York goes from 02:00 EST to 03:00 EDT.
    found = due_times(
        replace(job(times=("02:30",)), zone=NEW_YORK),
        utc("2026-03-08T00:00:00"),
        utc("2026-03-09T00:00:00"),
    )
    assert found == (utc("2026-03-08T07:00:00"),)


def test_a_time_that_happens_twice_is_kept_once_the_first_time() -> None:
    # 1 November 2026: New York goes from 02:00 EDT back to 01:00 EST.
    found = due_times(
        replace(job(times=("01:30",)), zone=NEW_YORK),
        utc("2026-11-01T00:00:00"),
        utc("2026-11-02T00:00:00"),
    )
    assert found == (utc("2026-11-01T05:30:00"),)


def test_every_sixty_minutes_counts_from_midnight_utc() -> None:
    found = due_times(
        replace(job(every_minutes=60), zone=NEW_YORK),
        utc("2026-03-08T01:10:00"),
        utc("2026-03-08T07:30:00"),
    )
    assert found == tuple(utc(f"2026-03-08T0{hour}:00:00") for hour in range(2, 8))


def test_the_range_leaves_its_start_out_and_keeps_its_end() -> None:
    every = job(every_minutes=15)
    found = due_times(
        replace(every, zone="UTC"),
        utc("2026-03-08T10:00:00"),
        utc("2026-03-08T10:30:00"),
    )
    assert found == (utc("2026-03-08T10:15:00"), utc("2026-03-08T10:30:00"))


def test_two_times_the_clocks_jump_over_give_one_instant() -> None:
    found = due_times(
        replace(job(times=("02:15", "02:45")), zone=NEW_YORK),
        utc("2026-03-08T00:00:00"),
        utc("2026-03-09T00:00:00"),
    )
    assert found == (utc("2026-03-08T07:00:00"),)


ZONES = ("America/New_York", "Pacific/Auckland", "Europe/London", "Asia/Kolkata")
# Days with a change of the clocks in one of the zones, and an ordinary one.
STARTS = (
    datetime(2026, 3, 7, tzinfo=UTC),
    datetime(2026, 4, 4, tzinfo=UTC),
    datetime(2026, 10, 24, tzinfo=UTC),
    datetime(2026, 10, 31, tzinfo=UTC),
    datetime(2026, 6, 10, tzinfo=UTC),
)


def _drawn_job(chance: random.Random, start: datetime) -> ScheduledJob:
    form = chance.choice(("every", "times", "once"))
    if form == "every":
        # A job takes only a step from 5 to 1440 that divides 1440.
        return job(every_minutes=chance.choice((5, 15, 45, 60, 90, 240, 1440)))
    clock = [f"{chance.randrange(24):02d}:{chance.randrange(60):02d}"]
    if form == "once":
        day = (start + timedelta(days=chance.randrange(3))).date()
        return job(once=f"{day.isoformat()} {clock[0]}")
    clock += [f"{chance.choice((1, 2, 3)):02d}:{chance.choice((0, 15, 30, 59)):02d}"]
    days = tuple(
        sorted(chance.sample(WEEKDAYS, chance.randint(1, 7)), key=WEEKDAYS.index)
    )
    return job(times=tuple(sorted(set(clock))), days=days)


@pytest.mark.parametrize("seed", range(40))
def test_the_scheduler_gives_what_the_oracle_gives(seed: int) -> None:
    chance = random.Random(seed)
    start = chance.choice(STARTS)
    zone = chance.choice(ZONES)
    drawn = replace(_drawn_job(chance, start), zone=zone)
    after = start + timedelta(
        minutes=chance.randrange(0, 600), seconds=chance.randrange(60)
    )
    upto = after + timedelta(
        hours=chance.randrange(1, 72), seconds=chance.randrange(60)
    )
    expected = due_times(drawn, after, upto)
    assert occurrences(drawn, after, upto) == expected, (drawn, after, upto)
    assert all(t.tzinfo is not None and t.utcoffset() == timedelta(0) for t in expected)
    assert all(instant.astimezone(UTC) == instant for instant in expected)
