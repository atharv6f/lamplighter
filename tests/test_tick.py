"""The tick's worked cases from the spec, and its rules for horizons."""

import dataclasses
from collections.abc import Mapping
from datetime import datetime

from lamplighter.core.tick import ON_TIME, TickPlan, catch_up_ends, tick
from lamplighter.ports import (
    AtTimes,
    Every,
    ScheduledJob,
    Until,
    job_session_id,
    utc_text,
)
from tests.schedule_kit import job, jobs_of, paused, utc


def plan(
    jobs: tuple[ScheduledJob, ...],
    horizon: Mapping[str, str],
    now: datetime,
    open_jobs: frozenset[str] = frozenset(),
    newest: Mapping[str, str] | None = None,
    check_hashes: Mapping[str, str | None] | None = None,
    skips: frozenset[tuple[str, str]] = frozenset(),
) -> TickPlan:
    return tick(jobs, horizon, newest or {}, now, open_jobs, check_hashes or {}, skips)


def at(text: str) -> str:
    return utc_text(utc(text))


def summary(found: TickPlan) -> list[tuple[str, str, str | None]]:
    return [(row.key, row.state, row.reason or row.mode) for row in found.rows]


HOURLY = jobs_of(job("hourly", every_minutes=60))
DAILY = jobs_of(job("daily", times=("07:30",)))


def test_an_hourly_job_after_a_sleep_collapses_all_but_the_newest() -> None:
    found = plan(HOURLY, {"hourly": at("2026-11-30 01:10")}, utc("2026-11-30 07:30"))
    assert summary(found) == [
        *[
            (f"hourly@2026-11-30T0{h}:00:00Z", "skipped", "collapsed")
            for h in range(2, 7)
        ],
        ("hourly@2026-11-30T07:00:00Z", "running", "catch_up"),
    ]
    assert found.horizons == {"hourly": at("2026-11-30 07:30")}


def test_a_tick_just_after_its_time_runs_it_on_time() -> None:
    found = plan(
        HOURLY, {"hourly": at("2026-11-30 06:59:50")}, utc("2026-11-30 07:00:05")
    )
    assert summary(found) == [("hourly@2026-11-30T07:00:00Z", "running", "on_time")]
    (claimed,) = found.rows
    assert claimed.session_id == job_session_id(claimed.key)
    assert claimed.claimed_at == at("2026-11-30 07:00:05")
    assert claimed.ended_at is None
    assert found.horizons == {"hourly": at("2026-11-30 07:00:05")}


def test_an_open_run_skips_the_newest_as_overlap() -> None:
    found = plan(
        HOURLY,
        {"hourly": at("2026-11-30 06:59:50")},
        utc("2026-11-30 07:00:05"),
        frozenset({"hourly"}),
    )
    assert summary(found) == [("hourly@2026-11-30T07:00:00Z", "skipped", "overlap")]
    (row,) = found.rows
    assert (row.mode, row.session_id, row.ended_at) == (None, None, row.claimed_at)


def test_a_daily_job_a_day_and_a_half_late_catches_up_the_newest() -> None:
    found = plan(DAILY, {"daily": at("2026-11-29 07:00")}, utc("2026-11-30 18:00"))
    assert summary(found) == [
        ("daily@2026-11-29T07:30:00Z", "skipped", "collapsed"),
        ("daily@2026-11-30T07:30:00Z", "running", "catch_up"),
    ]


def test_a_newest_occurrence_past_its_catch_up_window_is_too_late() -> None:
    found = plan(DAILY, {"daily": at("2026-11-29 07:00")}, utc("2026-12-01 06:00"))
    assert summary(found) == [
        ("daily@2026-11-29T07:30:00Z", "skipped", "collapsed"),
        ("daily@2026-11-30T07:30:00Z", "skipped", "too_late"),
    ]


def test_a_job_that_never_catches_up_is_too_late_after_a_wake() -> None:
    never = jobs_of(job("daily", times=("07:30",), catch_up_hours=0))
    found = plan(never, {"daily": at("2026-11-30 07:00")}, utc("2026-11-30 08:10"))
    assert summary(found) == [("daily@2026-11-30T07:30:00Z", "skipped", "too_late")]
    assert found.horizons == {"daily": at("2026-11-30 08:10")}


def test_a_job_that_never_catches_up_still_runs_just_after_its_time() -> None:
    never = jobs_of(job("daily", times=("07:30",), catch_up_hours=0))
    found = plan(never, {"daily": at("2026-11-30 07:00")}, utc("2026-11-30 07:31:30"))
    assert summary(found) == [("daily@2026-11-30T07:30:00Z", "running", "on_time")]


def test_a_job_due_two_minutes_before_a_wake_is_on_time_after_the_settle() -> None:
    # The wake at 07:32, seen by a tick at 07:32:15, then a minute with no job.
    never = jobs_of(job("daily", times=("07:30",), catch_up_hours=0))
    found = plan(never, {"daily": at("2026-11-30 07:00")}, utc("2026-11-30 07:33:15"))
    assert summary(found) == [("daily@2026-11-30T07:30:00Z", "running", "on_time")]


def test_a_newest_within_two_minutes_is_on_time_even_behind_collapsed_ones() -> None:
    found = plan(HOURLY, {"hourly": at("2026-11-30 01:10")}, utc("2026-11-30 07:01"))
    assert summary(found)[-1] == ("hourly@2026-11-30T07:00:00Z", "running", "on_time")


def test_a_wall_clock_that_stepped_back_writes_nothing_and_keeps_the_horizon() -> None:
    found = plan(HOURLY, {"hourly": at("2026-11-30 08:00")}, utc("2026-11-30 07:00"))
    assert found.rows == ()
    assert found.horizons == {"hourly": at("2026-11-30 08:00")}


def test_a_new_job_starts_at_now_with_no_rows() -> None:
    found = plan(HOURLY, {}, utc("2026-11-30 07:30"))
    assert found.rows == ()
    assert found.horizons == {"hourly": at("2026-11-30 07:30")}


def test_a_job_seen_again_starts_no_earlier_than_its_newest_row() -> None:
    newest = {"hourly": at("2026-11-30 09:00")}
    found = plan(HOURLY, {}, utc("2026-11-30 07:30"), newest=newest)
    assert found.horizons == {"hourly": at("2026-11-30 09:00")}


def test_a_job_removed_then_added_back_after_a_step_back_makes_no_key_twice() -> None:
    first = plan(
        HOURLY, {"hourly": at("2026-11-30 06:59:50")}, utc("2026-11-30 07:00:05")
    )
    newest = {"hourly": first.rows[-1].due_at}
    gone = plan(jobs_of(), first.horizons, utc("2026-11-30 07:10"), newest=newest)
    assert gone.removed == ("hourly",)
    # The wall clock steps back an hour while the job is gone.
    back = plan(HOURLY, {}, utc("2026-11-30 06:10"), newest=newest)
    assert back.horizons == {"hourly": newest["hourly"]}
    later = plan(HOURLY, back.horizons, utc("2026-11-30 07:00:30"), newest=newest)
    assert later.rows == ()
    after = plan(HOURLY, later.horizons, utc("2026-11-30 08:00:30"), newest=newest)
    assert [row.key for row in after.rows] == ["hourly@2026-11-30T08:00:00Z"]


def test_a_paused_job_writes_no_rows_and_moves_its_horizon_on() -> None:
    off = jobs_of(paused(job("hourly", every_minutes=60)))
    found = plan(off, {"hourly": at("2026-11-30 01:10")}, utc("2026-11-30 07:30"))
    assert found.rows == ()
    assert found.horizons == {"hourly": at("2026-11-30 07:30")}


def test_every_horizon_of_a_job_that_is_gone_is_removed() -> None:
    found = plan(
        HOURLY,
        {"hourly": at("2026-11-30 07:00"), "gone": at("2026-11-29 07:00")},
        utc("2026-11-30 07:30"),
    )
    assert found.removed == ("gone",)
    assert "gone" not in found.horizons


def test_with_no_job_left_every_horizon_is_removed() -> None:
    found = plan(
        (),
        {"a": at("2026-11-30 07:00"), "b": at("2026-11-30 07:00")},
        utc("2026-11-30 07:30"),
    )
    assert found == TickPlan(rows=(), horizons={}, removed=("a", "b"))


def test_rows_come_by_due_time_then_job_id_whatever_the_jobs_order() -> None:
    two = (job("zz", every_minutes=60), job("aa", every_minutes=30))
    horizons = {"zz": at("2026-11-30 05:10"), "aa": at("2026-11-30 05:10")}
    now = utc("2026-11-30 07:00:30")
    forward = plan(jobs_of(*two), horizons, now)
    backward = plan(jobs_of(*reversed(two)), horizons, now)
    assert forward == backward
    assert [(r.due_at[11:16], r.job_id) for r in forward.rows] == [
        ("05:30", "aa"),
        ("06:00", "aa"),
        ("06:00", "zz"),
        ("06:30", "aa"),
        ("07:00", "aa"),
        ("07:00", "zz"),
    ]


def test_each_row_carries_the_job_as_it_was() -> None:
    found = plan(DAILY, {"daily": at("2026-11-30 07:00")}, utc("2026-11-30 07:31"))
    (row,) = found.rows
    assert '"id":"daily"' in row.job_json
    assert row.deliver_to == "telegram"
    assert row.due_at == at("2026-11-30 07:30")


CHECK_HASH = "c" * 64
WAKE_HASH = "d" * 64


def test_a_claimed_row_keeps_the_hashes_of_its_check_and_wake_test() -> None:
    checked = dataclasses.replace(
        job("daily", times=("07:30",)), check="notes-tidy", wake_test="is-new"
    )
    hashes = {"notes-tidy": CHECK_HASH, "is-new": WAKE_HASH}
    found = plan(
        jobs_of(checked),
        {"daily": at("2026-11-29 07:00")},
        utc("2026-11-30 07:30"),
        check_hashes=hashes,
    )
    skipped, claimed = found.rows
    assert (claimed.state, claimed.check_hash, claimed.wake_hash) == (
        "running",
        CHECK_HASH,
        WAKE_HASH,
    )
    assert claimed.v == 2
    # A skipped row runs nothing, so it keeps no hash.
    assert (skipped.reason, skipped.check_hash, skipped.wake_hash) == (
        "collapsed",
        None,
        None,
    )


def test_a_file_not_there_at_the_claim_is_kept_as_missing() -> None:
    checked = dataclasses.replace(job("daily", times=("07:30",)), check="notes-tidy")
    found = plan(
        jobs_of(checked),
        {"daily": at("2026-11-30 07:00")},
        utc("2026-11-30 07:30"),
        check_hashes={"notes-tidy": None},
    )
    (claimed,) = found.rows
    assert (claimed.check_hash, claimed.wake_hash) == ("missing", None)


def test_the_claim_check_has_no_hash() -> None:
    found = plan(DAILY, {"daily": at("2026-11-30 07:00")}, utc("2026-11-30 07:30"))
    (claimed,) = found.rows
    assert (claimed.check_hash, claimed.wake_hash) == (None, None)


def test_a_due_time_you_skipped_is_written_skipped_by_you_and_not_run() -> None:
    found = plan(
        HOURLY,
        {"hourly": at("2026-11-30 06:59:50")},
        utc("2026-11-30 07:00:05"),
        skips=frozenset({("hourly", at("2026-11-30 07:00"))}),
    )
    assert summary(found) == [("hourly@2026-11-30T07:00:00Z", "skipped", "you")]
    (row,) = found.rows
    assert (row.mode, row.session_id, row.ended_at) == (None, None, row.claimed_at)
    assert found.horizons == {"hourly": at("2026-11-30 07:00:05")}


def test_your_skip_wins_over_collapsed_overlap_and_too_late() -> None:
    skips = frozenset(
        {("hourly", at("2026-11-30 03:00")), ("hourly", at("2026-11-30 07:00"))}
    )
    found = plan(
        HOURLY,
        {"hourly": at("2026-11-30 01:10")},
        utc("2026-11-30 07:30"),
        frozenset({"hourly"}),
        skips=skips,
    )
    reasons = {row.due_at: row.reason for row in found.rows}
    assert reasons[at("2026-11-30 03:00")] == "you"
    assert reasons[at("2026-11-30 04:00")] == "collapsed"
    assert reasons[at("2026-11-30 07:00")] == "you"
    late = plan(
        DAILY,
        {"daily": at("2026-11-29 07:00")},
        utc("2026-12-01 06:00"),
        skips=frozenset({("daily", at("2026-11-30 07:30"))}),
    )
    assert summary(late)[-1] == ("daily@2026-11-30T07:30:00Z", "skipped", "you")


def test_a_skip_of_another_job_or_time_changes_nothing() -> None:
    skips = frozenset(
        {("daily", at("2026-11-30 07:00")), ("hourly", at("2026-11-30 08:00"))}
    )
    found = plan(
        HOURLY,
        {"hourly": at("2026-11-30 06:59:50")},
        utc("2026-11-30 07:00:05"),
        skips=skips,
    )
    assert summary(found) == [("hourly@2026-11-30T07:00:00Z", "running", "on_time")]


def test_an_occurrence_may_catch_up_for_its_hours_and_at_least_its_minutes() -> None:
    due = "2026-11-26T07:00:00.000Z"
    assert catch_up_ends(due, 12) == "2026-11-26T19:00:00.000Z"
    assert catch_up_ends(due, 0) == utc_text(datetime.fromisoformat(due) + ON_TIME)


def test_a_job_whose_last_day_passed_in_a_sleep_catches_up_and_then_stops() -> None:
    last = dataclasses.replace(
        job("daily", times=("23:30",)), until=Until(date="2026-11-30")
    )
    found = plan((last,), {"daily": at("2026-11-29 23:40")}, utc("2026-12-01 01:00"))
    assert summary(found) == [("daily@2026-11-30T23:30:00Z", "running", "catch_up")]
    after = plan((last,), found.horizons, utc("2026-12-02 01:00"))
    assert after.rows == ()


def test_two_starts_on_one_moment_make_one_row() -> None:
    both = dataclasses.replace(
        job("both"), starts=(Every(60), AtTimes(("07:00", "07:20")))
    )
    found = plan((both,), {"both": at("2026-11-30 06:50")}, utc("2026-11-30 07:20:30"))
    assert summary(found) == [
        ("both@2026-11-30T07:00:00Z", "skipped", "collapsed"),
        ("both@2026-11-30T07:20:00Z", "running", "on_time"),
    ]
