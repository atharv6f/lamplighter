"""Which changes of a check can only make it tell you more, and so ask for no yes."""

import dataclasses
from datetime import UTC, datetime

import pytest

from lamplighter.core.watch_change import only_tells_more
from lamplighter.ports import (
    WEEKDAYS,
    AtTimes,
    Every,
    ScheduledJob,
    Topic,
    Until,
    Watch,
)
from tests.watch_kit import (
    ANYONE,
    EMAIL,
    LEASE,
    OFFICE,
    PAGE,
    PARKING,
    ROSA,
    check_job,
)

NOW = datetime(2026, 12, 26, 15, 0, tzinfo=UTC)
PAUSED = "2026-12-26T14:00:00.000Z"
BOTH = dataclasses.replace(EMAIL, tells=(LEASE, PARKING))
ANY_BILL = dataclasses.replace(ANYONE, tells=(Topic("the bill"),))


def of(watch: Watch, **fields: object) -> ScheduledJob:
    return dataclasses.replace(check_job(watch), **fields)  # pyright: ignore[reportArgumentType]


def watching(watch: Watch = EMAIL, **fields: object) -> Watch:
    return dataclasses.replace(watch, **fields)  # pyright: ignore[reportArgumentType]


def until(date: str | None = None, words: str | None = None) -> ScheduledJob:
    return of(EMAIL, until=Until(date, words))


def at(*times: str) -> ScheduledJob:
    return of(PAGE, starts=(AtTimes(times, WEEKDAYS),))


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (of(EMAIL), of(BOTH)),
        (of(EMAIL), of(EMAIL, name="Rosa and the lease")),
        (of(BOTH), of(watching(tells=(LEASE, Topic("parking"))))),
        (of(BOTH), of(watching(tells=(PARKING, LEASE)))),
        (of(EMAIL), of(watching(at_night="anything"))),
        (of(watching(at_night="nothing")), of(EMAIL)),
        (until("2027-01-30"), of(EMAIL)),
        (until("2027-01-30"), until("2027-02-15")),
        (until("2027-01-30", "it is signed"), until("2027-01-30")),
        (of(EMAIL, paused_at=PAUSED), of(EMAIL)),
        (of(EMAIL, paused_at=PAUSED), of(BOTH, paused_at=PAUSED)),
        (at("08:00"), at("08:00", "18:00")),
        (at("08:00"), of(PAGE, starts=(Every(60),))),
        (of(PAGE, starts=(Every(60),)), of(PAGE, starts=(Every(30),))),
    ],
)
def test_more_sooner_and_longer_need_no_yes(
    before: ScheduledJob, after: ScheduledJob
) -> None:
    assert only_tells_more(before, after, NOW)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (of(BOTH), of(EMAIL)),
        (of(EMAIL), of(watching(tells=(Topic("the lease"),)))),
        (of(EMAIL), of(watching(tells=(Topic(LEASE.about, "18:00"),)))),
        # A thing found at noon would be told the next morning, and not at 6 PM.
        (of(BOTH), of(watching(tells=(LEASE, Topic("parking", "09:00"))))),
        (of(ANYONE), of(ANY_BILL)),
        (of(ANY_BILL), of(ANYONE)),
        (of(EMAIL), of(watching(at_night="nothing"))),
        (of(watching(at_night="anything")), of(EMAIL)),
        (of(EMAIL), until("2027-01-30")),
        (until("2027-01-30"), until("2027-01-29")),
        (until("2027-01-30"), until(words="it is signed")),
        (until(words="it is signed"), until("2027-01-30", "it is signed")),
        (until(words="it is signed"), until(words="she wrote")),
        (of(EMAIL), of(EMAIL, paused_at=PAUSED)),
        (of(EMAIL), of(EMAIL, ended_at=PAUSED)),
        (of(EMAIL, paused_at=PAUSED), of(EMAIL, ended_at=PAUSED)),
        (at("08:00", "18:00"), at("08:00")),
        (at("08:15"), of(PAGE, starts=(Every(60),))),
        (of(PAGE, starts=(Every(30),)), of(PAGE, starts=(Every(60),))),
    ],
)
def test_what_could_keep_something_from_you_asks(
    before: ScheduledJob, after: ScheduledJob
) -> None:
    assert not only_tells_more(before, after, NOW)


@pytest.mark.parametrize(
    "after",
    [
        watching(looks_at=(ROSA,)),
        watching(looks_at=(ROSA, OFFICE, dataclasses.replace(ROSA, at="b@x.example"))),
        watching(account="gmail2"),
        watching(ANY_BILL, tells=(LEASE,)),
        watching(PAGE, tells=(LEASE,)),
    ],
)
def test_reading_anything_else_asks(after: Watch) -> None:
    assert not only_tells_more(of(EMAIL), of(after), NOW)


def test_another_name_for_one_address_does_not_ask() -> None:
    renamed = watching(looks_at=(dataclasses.replace(ROSA, name="Ms. Diaz"), OFFICE))
    assert only_tells_more(of(EMAIL), of(renamed), NOW)
