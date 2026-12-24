"""A day of your jobs over the link: its rows, its times still due, Activity's board."""

import asyncio
import dataclasses
from datetime import UTC
from typing import Any
from zoneinfo import ZoneInfo

from lamplighter.app.link.job_day import activity_board, job_day
from lamplighter.app.owner import Owner
from lamplighter.core import JobsReading
from lamplighter.core.link import day_span, due_times, job_record
from lamplighter.ports import JobSkip
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ActivityBoardParams,
    ActivityBoardReturns,
    JobDayParams,
    JobDayReturns,
    MarkedText,
)
from tests.link.jobs_bench import NOTES, PAGE_WATCH, JobsBench, claimed, skipped
from tests.owner_link.samples import sample_record
from tests.schedule_kit import job, jobs_file, utc

# The bench's clock reads 2026-11-26 07:35:12 UTC. Lisbon is on UTC in
# winter, so that is your day too.
DAY = "2026-11-26"
LINE = MarkedText(text="Made-up line.", source="harness", unseen=(), cut=False)
# Two jobs of a morning, and one on Mondays. 2026-11-26 is a Thursday.
BREW = job("brew-notes", times=("08:00",))
SORT = job("sort-mail", times=("09:00",))
MONDAYS = job("week-plan", times=("10:00",), days=("mon",))


def at(hour: int) -> str:
    return f"{DAY}T{hour:02d}:00:00.000Z"


def in_force(*jobs: Any) -> JobsReading:
    return JobsReading(jobs_file(*jobs), problem=None, failing_hash=None)


class Bench(JobsBench):
    """The jobs bench, with a day's reads."""

    def day(self, day: str = DAY) -> JobDayReturns:
        found = asyncio.run(job_day(self.context(), JobDayParams(day=day)))
        assert isinstance(found, JobDayReturns), found
        return found

    def board(self, day: str = DAY) -> ActivityBoardReturns:
        found = asyncio.run(
            activity_board(self.context(), ActivityBoardParams(day=day))
        )
        assert isinstance(found, ActivityBoardReturns), found
        return found


def lisbon() -> Bench:
    return Bench(reading=in_force(NOTES, PAGE_WATCH), owner=Owner(zone="Europe/Lisbon"))


def test_a_day_is_from_your_midnight_to_the_next() -> None:
    span = day_span(DAY, ZoneInfo("Asia/Kolkata"))
    assert span is not None
    start, end = span
    assert (start, end) == (
        utc("2026-11-25 18:30"),
        utc("2026-11-26 18:30"),
    )
    # The day the clocks go forward in Lisbon has 23 hours.
    short = day_span("2027-03-28", ZoneInfo("Europe/Lisbon"))
    assert short is not None
    start, end = (instant.astimezone(UTC) for instant in short)
    assert (end - start).total_seconds() == 23 * 3600


def test_text_that_is_not_a_day_in_its_one_form_is_no_day() -> None:
    for text in ("20261126", "2026-11-31", "26 November", "2026-11-26T00:00"):
        assert day_span(text, ZoneInfo("UTC")) is None, text


def test_due_times_start_at_the_start_and_stop_before_the_end() -> None:
    found = due_times(
        jobs_file(NOTES), utc("2026-11-26 08:00"), utc("2026-11-26 10:00"), set()
    )
    assert [due.at for due in found] == [
        "2026-11-26T08:00:00.000Z",
        "2026-11-26T09:00:00.000Z",
    ]


def test_the_day_gives_its_rows_and_the_times_still_due_soonest_first() -> None:
    bench = lisbon()
    yesterday = claimed(NOTES, "2026-11-25 23:00")
    morning = claimed(NOTES, "2026-11-26 06:00")
    watch = skipped(PAGE_WATCH, "2026-11-26 06:30")
    bench.write(yesterday, morning, watch)
    bench.ledger.skipped = (JobSkip("notes", "2026-11-26T09:00:00.000Z"),)
    found = bench.day()
    assert [o.key for o in found.occurrences] == [morning.key, watch.key]
    first = found.upcoming[:4]
    assert [(due.at, due.job.job, due.skipped) for due in first] == [
        ("2026-11-26T08:00:00.000Z", "notes", False),
        ("2026-11-26T08:00:00.000Z", "page-watch", False),
        ("2026-11-26T08:30:00.000Z", "page-watch", False),
        ("2026-11-26T09:00:00.000Z", "notes", True),
    ]
    assert found.upcoming[0].job.private is False
    assert found.upcoming[1].job.private is True
    # 16 hours of the hourly job and 32 of the half-hourly one are left.
    assert len(found.upcoming) == 16 + 32
    assert found.upcoming[-1].at == "2026-11-26T23:30:00.000Z"


def test_a_day_in_your_zone_takes_the_rows_of_your_midnights() -> None:
    bench = Bench(reading=in_force(NOTES), owner=Owner(zone="Asia/Kolkata"))
    before, inside, after = (
        claimed(NOTES, "2026-11-25 18:00"),
        claimed(NOTES, "2026-11-25 19:00"),
        claimed(NOTES, "2026-11-26 19:00"),
    )
    bench.write(before, inside, after)
    keys = [o.key for o in bench.day().occurrences]
    assert inside.key in keys and before.key not in keys and after.key not in keys
    # The day ends at 18:30 UTC, so the last time still due is 18:00.
    assert bench.day().upcoming[-1].at == "2026-11-26T18:00:00.000Z"


def test_a_past_day_has_nothing_still_due_and_a_paused_job_never_has() -> None:
    paused = dataclasses.replace(NOTES, enabled=False)
    bench = Bench(reading=in_force(paused, PAGE_WATCH), owner=Owner(zone="UTC"))
    assert bench.day("2026-11-25").upcoming == ()
    assert {due.job.job for due in bench.day("2026-11-27").upcoming} == {"page-watch"}


def test_with_no_jobs_ever_in_force_nothing_is_due() -> None:
    assert Bench().day().upcoming == ()


def test_a_day_it_cannot_read_is_refused() -> None:
    bench = lisbon()
    for call in (job_day, activity_board):
        params: Any = (JobDayParams if call is job_day else ActivityBoardParams)(
            day="tomorrow"
        )
        found = asyncio.run(call(bench.context(), params))
        assert isinstance(found, Refusal) and found.reason == "bad_request"


def test_the_board_puts_only_passed_runs_in_done() -> None:
    bench = lisbon()
    passed, failed, unknown, still = (
        claimed(NOTES, "2026-11-26 03:00"),
        claimed(NOTES, "2026-11-26 04:00"),
        claimed(NOTES, "2026-11-26 05:00"),
        claimed(NOTES, "2026-11-26 06:00"),
    )
    bench.write(passed, failed, unknown, still)
    for row in (passed, failed, unknown, still):
        bench.ran(row, "job")
    bench.judged(passed, "pass")
    bench.judged(failed, "fail")
    bench.judged(unknown, "unknown")
    bench.status = sample_record(records.Status, working=())
    found = bench.board()
    assert [run.session for run in found.done] == [passed.session_id]


def test_the_board_s_other_columns_come_from_one_read() -> None:
    bench = lisbon()
    refused = claimed(NOTES, "2026-11-26 05:00")
    ran = claimed(NOTES, "2026-11-26 06:00")
    collapsed = skipped(PAGE_WATCH, "2026-11-26 06:30")
    bench.write(refused, ran, collapsed)
    moved = bench.ledger.move(refused.key, "refused", "check_missing", at(5))
    assert asyncio.run(moved) is None
    working = records.Working(
        session="w" * 64, step=3, since="2026-11-26T07:30:00.000Z"
    )
    bench.status = sample_record(records.Status, working=(working,))
    failed_run = records.AttentionEntry(
        id="failed_run:r1",
        kind="failed_run",
        since="2026-11-26T05:00:00.000Z",
        line=LINE,
    )
    question = records.AttentionEntry(
        id="question:q1", kind="question", since="2026-11-26T07:00:00.000Z", line=LINE
    )
    bench.needs_you = (failed_run, question)
    found = bench.board()
    assert found.running == (working,)
    assert [entry.id for entry in found.needs_you] == ["question:q1", "failed_run:r1"]
    assert [o.key for o in found.did_not_run] == [refused.key, collapsed.key]
    assert [(due.at, due.job.job) for due in found.up_next] == [
        ("2026-11-26T08:00:00.000Z", "notes"),
        ("2026-11-26T08:00:00.000Z", "page-watch"),
    ]
    assert found.done == ()


def late_evening(*jobs: Any) -> Bench:
    # 22:53 on the Thursday, after the last morning job of the day ran.
    bench = Bench(reading=in_force(*jobs), owner=Owner(zone="UTC"))
    bench.clock.wall = utc("2026-11-26 22:53")
    bench.status = sample_record(records.Status, working=())
    return bench


def test_late_in_the_evening_up_next_holds_tomorrow_s_times() -> None:
    bench = late_evening(SORT, BREW)
    assert bench.day().upcoming == ()
    assert [(due.at, due.job.job) for due in bench.board().up_next] == [
        ("2026-11-27T08:00:00.000Z", "brew-notes"),
        ("2026-11-27T09:00:00.000Z", "sort-mail"),
    ]


def test_up_next_gives_each_job_once_at_the_time_its_own_record_calls_next() -> None:
    bench = late_evening(NOTES, BREW, MONDAYS)
    now = bench.clock.now()
    found = {due.job.job: due.at for due in bench.board().up_next}
    for each in (NOTES, BREW, MONDAYS):
        assert found[each.id] == job_record(each, "UTC", None, now).next_due
    # The weekly job is next due on Monday, four days on.
    assert found["week-plan"] == "2026-11-30T10:00:00.000Z"


def test_a_paused_job_is_never_up_next() -> None:
    bench = late_evening(dataclasses.replace(BREW, enabled=False), SORT)
    assert [due.job.job for due in bench.board().up_next] == ["sort-mail"]


def test_skipped_times_are_up_next_marked_with_the_time_after_them() -> None:
    bench = late_evening(BREW)
    bench.ledger.skipped = (
        JobSkip("brew-notes", "2026-11-27T08:00:00.000Z"),
        JobSkip("brew-notes", "2026-11-28T08:00:00.000Z"),
    )
    assert [(due.at, due.skipped) for due in bench.board().up_next] == [
        ("2026-11-27T08:00:00.000Z", True),
        ("2026-11-28T08:00:00.000Z", True),
        ("2026-11-29T08:00:00.000Z", False),
    ]


def test_up_next_is_about_now_whatever_day_is_asked() -> None:
    # No zone set, and the Mac west of UTC: at 18:00 there on the 26th it is
    # already the 27th in UTC, the service's day. Up next must still show
    # tomorrow's time on the day the app calls today.
    bench = late_evening(BREW)
    bench.owner = Owner(zone=None)
    bench.clock.wall = utc("2026-11-27 02:00")
    for day in ("2026-11-26", "2026-11-27"):
        assert [due.at for due in bench.board(day).up_next] == [
            "2026-11-27T08:00:00.000Z"
        ]
