"""The instants of a schedule, in a named zone, across the changes of the clocks."""

from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from lamplighter.core import schedule
from lamplighter.core.schedule import local_instant, occurrence_key
from lamplighter.ports import WEEKDAYS, AtTimes, Every, Once, ScheduledJob, Until
from tests.schedule_kit import PAUSED_AT, job, utc

NEW_YORK = "America/New_York"
AUCKLAND = "Pacific/Auckland"


def occurrences(
    found: ScheduledJob, zone: str, after: datetime, upto: datetime
) -> tuple[datetime, ...]:
    return schedule.occurrences(replace(found, zone=zone), after, upto)


def next_after(found: ScheduledJob, zone: str, after: datetime) -> datetime | None:
    return schedule.next_after(replace(found, zone=zone), after)


def test_a_time_the_clocks_jump_over_runs_at_the_next_minute_that_exists() -> None:
    found = occurrences(
        job(times=("02:30",)),
        NEW_YORK,
        utc("2026-03-08 00:00"),
        utc("2026-03-09 00:00"),
    )
    assert found == (utc("2026-03-08 07:00"),)


def test_a_time_that_happens_twice_runs_once_at_the_first() -> None:
    found = occurrences(
        job(times=("01:30",)),
        NEW_YORK,
        utc("2026-11-01 00:00"),
        utc("2026-11-02 00:00"),
    )
    assert found == (utc("2026-11-01 05:30"),)


def test_two_times_that_land_on_one_instant_give_one_occurrence() -> None:
    found = occurrences(
        job(times=("02:30", "03:00")),
        NEW_YORK,
        utc("2026-03-08 00:00"),
        utc("2026-03-08 12:00"),
    )
    assert found == (utc("2026-03-08 07:00"),)


def test_an_hourly_job_across_a_sleep() -> None:
    found = occurrences(
        job(every_minutes=60), "UTC", utc("2026-11-30 01:10"), utc("2026-11-30 07:30")
    )
    assert found == tuple(utc(f"2026-11-30 0{h}:00") for h in range(2, 8))


def test_every_minutes_follows_utc_not_the_zone() -> None:
    found = occurrences(
        job(every_minutes=1440),
        "Pacific/Auckland",
        utc("2026-12-01 00:30"),
        utc("2026-12-03 00:30"),
    )
    assert found == (utc("2026-12-02 00:00"), utc("2026-12-03 00:00"))


@pytest.mark.parametrize("minutes", [5, 15, 45, 60, 90, 360, 1440])
def test_every_minutes_gives_its_share_of_each_utc_day(minutes: int) -> None:
    for zone in ("UTC", NEW_YORK, "Pacific/Auckland"):
        for day in (date(2026, 3, 8), date(2026, 11, 1), date(2026, 6, 1)):
            start = datetime.combine(day, time(0), tzinfo=UTC)
            found = occurrences(
                job(every_minutes=minutes),
                zone,
                start - timedelta(seconds=1),
                start + timedelta(days=1) - timedelta(seconds=1),
            )
            assert len(found) == 1440 // minutes
            assert found[0] == start


def test_a_once_job_has_one_instant_inside_the_range_and_none_outside() -> None:
    once = job(once="2026-12-01 09:00")
    zone = "Pacific/Auckland"
    at = utc("2026-11-30 20:00")
    assert occurrences(once, zone, at - timedelta(hours=1), at) == (at,)
    assert occurrences(once, zone, at, at + timedelta(days=9)) == ()


def test_the_range_is_open_below_and_closed_above() -> None:
    hourly = job(every_minutes=60)
    at = utc("2026-11-30 07:00")
    assert occurrences(hourly, "UTC", at, at + timedelta(minutes=59)) == ()
    assert occurrences(hourly, "UTC", at - timedelta(minutes=1), at) == (at,)


def test_an_empty_or_backward_range_has_nothing() -> None:
    at = utc("2026-11-30 07:00")
    assert occurrences(job(every_minutes=60), "UTC", at, at) == ()
    assert occurrences(job(every_minutes=60), "UTC", at, at - timedelta(days=1)) == ()


def test_days_pick_the_local_weekday() -> None:
    # 07:30 on a Monday in Auckland is a Sunday in UTC.
    monday = job(times=("07:30",), days=("mon",))
    found = occurrences(
        monday, "Pacific/Auckland", utc("2026-11-28 00:00"), utc("2026-12-06 00:00")
    )
    assert found == (utc("2026-11-29 18:30"),)


@pytest.mark.parametrize("zone", ["UTC", NEW_YORK, "Pacific/Auckland"])
def test_a_daily_time_falls_once_a_local_day_all_year(zone: str) -> None:
    # 02:30 does not exist on the day the clocks jump forward, and runs at
    # 03:00 there. On the day they fall back it runs once, whether it
    # happens twice, as in Auckland, or once, as in New York.
    times = ("00:30", "02:30", "07:30", "23:59")
    tz = ZoneInfo(zone)
    found = occurrences(
        job(times=times), zone, utc("2025-12-30 00:00"), utc("2027-01-02 00:00")
    )
    by_day: dict[date, list[str]] = {}
    for instant in found:
        local = instant.astimezone(tz)
        by_day.setdefault(local.date(), []).append(local.strftime("%H:%M"))
    odd = {
        day: shown
        for day, shown in by_day.items()
        if date(2026, 1, 1) <= day <= date(2026, 12, 31) and shown != list(times)
    }
    assert len([d for d in by_day if d.year == 2026]) == 365
    if zone == "UTC":
        assert odd == {}
        return
    ((day, shown),) = odd.items()
    assert shown == ["00:30", "03:00", "07:30", "23:59"]
    assert tz.utcoffset(datetime.combine(day, time(0))) != tz.utcoffset(
        datetime.combine(day, time(23, 59))
    )


@pytest.mark.parametrize(
    ("zone", "at", "after", "local"),
    [
        # The clocks move by 30 minutes, from 02:00 to 02:30.
        ("Australia/Lord_Howe", "02:15", "2026-10-03 12:00", "2026-10-04 02:30"),
        # An offset of 12:45 that jumps from 02:45 to 03:45.
        ("Pacific/Chatham", "03:00", "2026-09-26 12:00", "2026-09-27 03:45"),
    ],
)
def test_a_jump_of_another_size_runs_at_the_first_minute_after_it(
    zone: str, at: str, after: str, local: str
) -> None:
    start = utc(after)
    (found,) = occurrences(job(times=(at,)), zone, start, start + timedelta(days=1))
    assert found.astimezone(ZoneInfo(zone)).strftime("%Y-%m-%d %H:%M") == local


def test_a_time_that_happens_twice_in_auckland_runs_at_the_first() -> None:
    # The clocks fall back from 03:00 to 02:00, so 02:30 is at +13 and +12.
    found = occurrences(
        job(times=("02:30",)),
        "Pacific/Auckland",
        utc("2026-04-04 00:00"),
        utc("2026-04-05 12:00"),
    )
    assert found == (utc("2026-04-04 13:30"),)


def test_a_zone_half_an_hour_off_the_hour() -> None:
    found = occurrences(
        job(times=("09:00",)),
        "Asia/Kolkata",
        utc("2026-03-07 00:00"),
        utc("2026-03-08 00:00"),
    )
    assert found == (utc("2026-03-07 03:30"),)


def test_a_jump_at_midnight_keeps_the_local_weekday() -> None:
    # Havana's clocks jump from 00:00 to 01:00 on a Sunday, so 00:30 that
    # Sunday runs at 01:00, still Sunday.
    sunday = job(times=("00:30",), days=("sun",))
    found = occurrences(
        sunday, "America/Havana", utc("2026-03-07 12:00"), utc("2026-03-15 12:00")
    )
    assert found == (utc("2026-03-08 05:00"), utc("2026-03-15 04:30"))


@pytest.mark.parametrize(
    ("once", "zone"),
    [("2000-01-01 00:00", "Pacific/Kiritimati"), ("2999-12-31 23:59", "Etc/GMT+12")],
)
def test_a_once_job_at_either_end_of_its_years_has_an_instant(
    once: str, zone: str
) -> None:
    whole = occurrences(
        job(once=once),
        zone,
        datetime(1999, 1, 1, tzinfo=UTC),
        datetime(3001, 1, 1, tzinfo=UTC),
    )
    assert len(whole) == 1


def test_some_days_limit_a_times_job_to_their_weekdays() -> None:
    weekdays = job(times=("07:30",), days=WEEKDAYS[:5])
    found = occurrences(
        weekdays, NEW_YORK, utc("2026-11-29 00:00"), utc("2026-12-13 00:00")
    )
    assert len(found) == 10
    tz = ZoneInfo(NEW_YORK)
    assert all(i.astimezone(tz).weekday() < 5 for i in found)


def test_a_local_date_that_never_happened_has_no_instant() -> None:
    # Samoa moved across the date line and skipped 30 December 2011.
    assert (
        local_instant(date(2011, 12, 30), time(9, 0), ZoneInfo("Pacific/Apia")) is None
    )


def test_the_key_names_the_job_and_the_instant_in_utc() -> None:
    at = datetime(2026, 11, 30, 7, 30, tzinfo=ZoneInfo("Pacific/Auckland"))
    assert occurrence_key("morning-notes", at) == "morning-notes@2026-11-29T18:30:00Z"


def test_the_next_instant_of_each_kind_of_job() -> None:
    after = utc("2026-11-26 07:35")  # a Thursday
    assert next_after(job(every_minutes=60), "UTC", after) == utc("2026-11-26 08:00")
    # Monday's time is the better part of a week away.
    weekly = job(times=("09:00",), days=("mon",))
    assert next_after(weekly, NEW_YORK, after) == utc("2026-11-30 14:00")
    ahead = job(once="2026-12-01T09:00")
    assert next_after(ahead, "UTC", after) == utc("2026-12-01 09:00")
    assert next_after(job(once="2026-11-26T07:35"), "UTC", after) is None


def test_the_next_instant_is_after_the_given_one_not_at_it() -> None:
    at = utc("2026-11-26 08:00")
    assert next_after(job(every_minutes=60), "UTC", at) == utc("2026-11-26 09:00")


def test_a_job_with_several_starts_has_the_times_of_all_of_them_in_order() -> None:
    several = replace(
        job(),
        starts=(
            AtTimes(("09:00", "12:00")),
            Every(360),
            Once("2026-11-30 10:15"),
        ),
    )
    found = occurrences(
        several, "UTC", utc("2026-11-30 08:00"), utc("2026-11-30 13:00")
    )
    # 12:00 is given by two of the starts, and is one time.
    assert found == tuple(utc(f"2026-11-30 {at}") for at in ("09:00", "10:15", "12:00"))
    after = utc("2026-11-30 09:00")
    assert next_after(several, "UTC", after) == utc("2026-11-30 10:15")


def test_a_job_has_no_time_after_its_last_day_in_its_own_zone() -> None:
    last = replace(job(every_minutes=720), until=Until(date="2026-12-01"))
    # The first of December in Auckland is over at 11:00 UTC that day.
    found = occurrences(
        last, AUCKLAND, utc("2026-11-30 13:00"), utc("2026-12-03 00:00")
    )
    assert found == (utc("2026-12-01 00:00"),)
    assert next_after(last, AUCKLAND, utc("2026-12-01 00:00")) is None
    # A Mac that slept past the end still finds the time before it.
    late = occurrences(last, AUCKLAND, utc("2026-11-30 13:00"), utc("2026-12-09 00:00"))
    assert late == found


def test_a_time_at_the_midnight_that_ends_a_job_is_after_its_last_day() -> None:
    last = replace(job(every_minutes=720), until=Until(date="2026-12-01"))
    assert occurrences(
        last, "UTC", utc("2026-12-01 11:00"), utc("2026-12-02 12:00")
    ) == (utc("2026-12-01 12:00"),)
    assert next_after(last, "UTC", utc("2026-12-01 12:00")) is None


def test_words_for_the_end_stop_no_time() -> None:
    worded = replace(job(every_minutes=720), until=Until(words="when I take a job"))
    assert next_after(worded, "UTC", utc("2030-01-01 00:00")) is not None


def test_a_paused_job_has_no_time_until_the_day_it_goes_on() -> None:
    paused = replace(
        job(every_minutes=720), paused_at=PAUSED_AT, paused_until="2026-12-02"
    )
    found = occurrences(paused, "UTC", utc("2026-11-30 00:00"), utc("2026-12-02 12:00"))
    assert found == (utc("2026-12-02 00:00"), utc("2026-12-02 12:00"))
    assert next_after(paused, "UTC", utc("2026-11-30 00:00")) == utc("2026-12-02 00:00")
    for_good = replace(paused, paused_until=None)
    assert next_after(for_good, "UTC", utc("2026-11-30 00:00")) is None


def test_a_job_you_ended_has_no_time() -> None:
    ended = replace(job(every_minutes=720), ended_at=PAUSED_AT)
    assert next_after(ended, "UTC", utc("2026-11-30 00:00")) is None
