"""Whether a job is on, paused or ended at a moment, by the clock alone."""

import dataclasses
from datetime import datetime

import pytest

from lamplighter.core.job_change import ended, only_pauses, paused_from, turned_on
from lamplighter.core.job_state import ends_at, goes_on_at, job_state
from lamplighter.ports import ScheduledJob, Until, utc_text
from tests.schedule_kit import job, utc

NOW = utc("2026-12-20T12:00")
AT = utc_text(NOW)


def made(**fields: object) -> ScheduledJob:
    return dataclasses.replace(job(zone="Pacific/Auckland"), **fields)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("fields", "state"),
    [
        ({}, "on"),
        ({"until": Until(words="The ferry leaves.")}, "on"),
        ({"until": Until("2026-12-21")}, "on"),
        ({"until": Until("2026-12-20")}, "ended"),
        ({"ended_at": AT}, "ended"),
        ({"paused_at": AT}, "paused"),
        ({"paused_at": AT, "paused_until": "2026-12-22"}, "paused"),
        # It is already the 21st in the zone of the job.
        ({"paused_at": AT, "paused_until": "2026-12-21"}, "on"),
        ({"paused_at": AT, "until": Until("2026-12-20")}, "ended"),
    ],
)
def test_a_job_is_on_paused_or_ended(fields: dict[str, object], state: str) -> None:
    assert job_state(made(**fields), NOW) == state


@pytest.mark.parametrize(
    ("at", "state"),
    [("2026-12-20T10:59", "on"), ("2026-12-20T11:00", "ended")],
)
def test_a_job_ends_when_its_last_day_is_over_where_it_is(at: str, state: str) -> None:
    # Midnight in Auckland, thirteen hours ahead in December.
    assert job_state(made(until=Until("2026-12-20")), utc(at)) == state


def test_a_day_of_twenty_three_hours_ends_at_its_own_midnight() -> None:
    # New York's clocks go forward on 8 March 2026.
    until = Until("2026-03-08")
    ends = ends_at(dataclasses.replace(job(zone="America/New_York"), until=until))
    assert ends == utc("2026-03-09T04:00")


@pytest.mark.parametrize(
    ("at", "state"),
    [("2026-12-20T10:59", "paused"), ("2026-12-20T11:00", "on")],
)
def test_a_pause_is_over_when_its_day_starts_where_the_job_is(
    at: str, state: str
) -> None:
    paused = made(paused_at=AT, paused_until="2026-12-21")
    assert job_state(paused, utc(at)) == state


def test_a_job_with_no_day_neither_ends_nor_goes_on_by_itself() -> None:
    assert ends_at(made(until=Until(words="Later."))) is None
    assert goes_on_at(made(paused_at=AT)) is None


def test_a_pause_is_dated_and_turning_it_on_takes_it_off() -> None:
    paused = paused_from(made(), NOW, "2026-12-24")
    assert (paused.paused_at, paused.paused_until) == (AT, "2026-12-24")
    assert turned_on(paused, NOW) == made()
    # One that is paused, or has ended, is left as it is.
    later = utc("2026-12-20T13:00")
    assert paused_from(paused, later) == paused
    assert paused_from(made(ended_at=AT), later) == made(ended_at=AT)


def test_a_pause_that_is_over_can_be_paused_again() -> None:
    over = made(paused_at=AT, paused_until="2026-12-21")
    later = utc("2026-12-22T12:00")
    assert paused_from(over, later).paused_at == utc_text(later)
    assert paused_from(over, later).paused_until is None


def test_a_job_that_is_ended_is_no_longer_paused() -> None:
    paused = made(paused_at=AT, paused_until="2026-12-24")
    assert ended(paused, NOW) == made(ended_at=AT)
    later = utc("2026-12-20T13:00")
    assert ended(made(ended_at=AT), later) == made(ended_at=AT)


@pytest.mark.parametrize(
    ("until", "after"),
    [
        (Until("2026-12-19"), None),
        (Until("2026-12-19", "The ferry leaves."), Until(words="The ferry leaves.")),
        (Until("2026-12-30"), Until("2026-12-30")),
    ],
)
def test_turning_on_a_job_that_ended_takes_off_a_last_day_that_has_passed(
    until: Until, after: Until | None
) -> None:
    on = turned_on(made(ended_at=AT, until=until), NOW)
    assert on == made(until=after)
    assert job_state(on, NOW) == "on"


@pytest.mark.parametrize(
    ("before", "after", "only"),
    [
        (made(), made(paused_at=AT), True),
        (made(), made(paused_at=AT, paused_until="2026-12-24"), True),
        (made(), made(paused_at=AT, name="Mine"), False),
        (made(), made(name="Mine"), False),
        (made(paused_at=AT), made(paused_at=AT), False),
        (made(), made(ended_at=AT), False),
    ],
)
def test_only_a_pause_and_nothing_beside_it_is_one(
    before: ScheduledJob, after: ScheduledJob, only: bool
) -> None:
    assert only_pauses(before, after, NOW) is only


def test_the_clock_s_own_zone_does_not_matter() -> None:
    there = datetime.fromisoformat("2026-12-21T00:00+13:00")
    assert job_state(made(until=Until("2026-12-20")), there) == "ended"
