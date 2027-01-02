"""The run ledger over the link: pages of rows, each with its newest run, the mark."""

import asyncio
from typing import Any

from lamplighter.app.link.job_runs import job_runs
from lamplighter.app.link.marks import marks_of
from lamplighter.ports import Failure, sign_in_wait_reason
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import JobRunsParams, JobRunsReturns
from tests.link.jobs_bench import NOTES, PAGE_WATCH, JobsBench, claimed, skipped


class Bench(JobsBench):
    """The jobs bench, with the run ledger's own reads."""

    def runs(self, **params: Any) -> JobRunsReturns:
        found = asyncio.run(job_runs(self.context(), JobRunsParams(**params)))
        assert isinstance(found, JobRunsReturns), found
        return found

    def refused(self, **params: Any) -> Refusal:
        found = asyncio.run(job_runs(self.context(), JobRunsParams(**params)))
        assert isinstance(found, Refusal), found
        return found

    def mark(self) -> str:
        found = asyncio.run(marks_of(self.context(), ["job_runs"]))
        assert not isinstance(found, Failure), found
        return found["job_runs"]


def test_each_row_comes_with_its_newest_run_and_the_tries_its_job_took() -> None:
    bench = Bench()
    early, late = claimed(NOTES, "2026-12-01 08:00"), claimed(NOTES, "2026-12-01 09:00")
    never = skipped(PAGE_WATCH, "2026-12-01 08:30")
    bench.write(early, never, late)
    # A repair is a second try. Your reply after it is no run of the job, so
    # the row still shows the repair's, and running it again runs the job.
    bench.ran(early, "job", "repair", "message")
    bench.ran(late, "job")
    found = bench.runs()
    assert [o.key for o in found.occurrences] == [late.key, never.key, early.key]
    newest, unrun, repaired = found.occurrences
    assert (newest.run, newest.tries, newest.session) == (
        "notes-run-4",
        1,
        late.session_id,
    )
    assert (unrun.run, unrun.tries, unrun.session) == (None, 0, None)
    assert unrun.job.kept_here and unrun.reason == "collapsed"
    assert (repaired.run, repaired.tries) == ("notes-run-2", 2)
    assert [run.id for run in found.runs] == ["notes-run-4", "notes-run-2"]
    assert found.next is None


def test_a_claimed_row_whose_session_has_not_started_has_no_run_yet() -> None:
    bench = Bench()
    row = claimed(NOTES, "2026-12-01 09:00")
    bench.write(row)
    (found,) = bench.runs().occurrences
    assert (found.state, found.run, found.tries) == ("running", None, 0)


def test_pages_walk_the_ledger_once_each_with_a_cursor() -> None:
    bench = Bench()
    rows = [skipped(NOTES, f"2026-12-01 {hour:02d}:00") for hour in range(5)]
    bench.write(*rows)
    first = bench.runs(limit=2)
    second = bench.runs(limit=2, cursor=first.next)
    third = bench.runs(limit=2, cursor=second.next)
    walked = [o.key for page in (first, second, third) for o in page.occurrences]
    assert walked == [row.key for row in reversed(rows)]
    assert first.next is not None and third.next is None
    # The mark is the same on each page, as nothing moved between them.
    assert first.rev == second.rev == third.rev == bench.mark()


def test_the_filters_are_the_ledger_s() -> None:
    bench = Bench()
    notes, watch = (
        claimed(NOTES, "2026-12-01 08:00"),
        skipped(PAGE_WATCH, "2026-12-01 09:00"),
    )
    bench.write(notes, watch)
    assert [o.key for o in bench.runs(job="notes").occurrences] == [notes.key]
    assert [o.key for o in bench.runs(states=("skipped",)).occurrences] == [watch.key]
    found = bench.runs(from_="2026-12-01T08:30:00.000Z", to="2026-12-01T09:30:00.000Z")
    assert [o.key for o in found.occurrences] == [watch.key]


def test_a_cursor_time_or_limit_it_cannot_read_is_refused() -> None:
    bench = Bench()
    for params in (
        {"cursor": "not a cursor"},
        {"cursor": "2026-12-01T08:00:00.000Z "},
        {"from_": "2026-12-01T08:00:00Z"},
        {"to": "yesterday"},
        {"limit": 0},
    ):
        assert bench.refused(**params).reason == "bad_request", params


def test_the_mark_moves_when_a_row_comes_ends_or_moves_on_and_not_otherwise() -> None:
    bench = Bench()
    row = claimed(NOTES, "2026-12-01 09:00")
    first = bench.mark()
    bench.write(row)
    written = bench.mark()
    assert written != first and bench.mark() == written
    bench.ran(row, "job")
    started = bench.mark()
    assert started != written
    assert (
        asyncio.run(
            bench.ledger.move(row.key, "waiting", None, "2026-12-01T09:01:00.000Z")
        )
        is None
    )
    waiting = bench.mark()
    assert waiting != started
    signed_out = sign_in_wait_reason("mail")
    at = "2026-12-01T09:01:30.000Z"
    assert asyncio.run(bench.ledger.move(row.key, "waiting", signed_out, at)) is None
    assert bench.mark() != waiting
    waiting = bench.mark()
    bench.ran(row, "repair")
    repaired = bench.mark()
    assert repaired != waiting
    assert (
        asyncio.run(bench.ledger.move(row.key, "ok", None, "2026-12-01T09:02:00.000Z"))
        is None
    )
    assert bench.mark() not in (first, written, started, waiting, repaired)


def test_a_ledger_that_fails_fails_the_page_and_the_mark() -> None:
    bench = Bench()
    broken = Failure(kind="unavailable", effect="none", message="made up", source="T")
    bench.ledger.fail_next = broken
    assert asyncio.run(job_runs(bench.context(), JobRunsParams())) == broken
    bench.ledger.fail_next = broken
    assert asyncio.run(marks_of(bench.context(), ["job_runs"])) == broken
