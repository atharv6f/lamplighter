"""What each job last came to, over the link."""

import asyncio

from lamplighter.app.link.job_newest import job_newest
from lamplighter.core.event_types import RUN_SEEN
from lamplighter.ports import Failure, OccurrenceRow, OccurrenceState
from lamplighter.ports.owner_records import JobNewestParams, JobNewestReturns
from tests.link.feeds import save_made
from tests.link.jobs_bench import NOTES, PAGE_WATCH, JobsBench, claimed, skipped
from tests.saved_jobs_kit import store_of

ENDED = "2026-12-01T09:05:00.000Z"


class Bench(JobsBench):
    """The jobs bench, with the read of each job's newest result."""

    def came_to(self) -> JobNewestReturns:
        found = asyncio.run(job_newest(self.context(), JobNewestParams()))
        assert not isinstance(found, Failure), found
        return found

    def ended(self, row: OccurrenceRow, state: OccurrenceState) -> None:
        """Write a time of a job whose run has ended so."""
        self.write(row)
        self.ran(row, "job")
        self.move(row, state, ENDED)

    def mark_seen(self, row: OccurrenceRow, *runs: str) -> None:
        """Save your mark on the runs, in the side log of the row's session."""
        made = self.made[row.session_id or ""]
        payload = {"session": row.session_id, "runs": list(runs)}
        asyncio.run(save_made(self.log, made.side(RUN_SEEN, payload)))


def test_each_job_gives_the_newest_of_its_times_that_is_over() -> None:
    bench = Bench(saved=store_of(NOTES, PAGE_WATCH))
    early, late = claimed(NOTES, "2026-12-01 07:00"), claimed(NOTES, "2026-12-01 08:00")
    at_work, watched = (
        claimed(NOTES, "2026-12-01 09:00"),
        claimed(PAGE_WATCH, "2026-12-01 06:30"),
    )
    bench.ended(watched, "failed")
    bench.ended(early, "ok")
    bench.ended(late, "ok")
    # A time at work, or one with nothing new, leaves the one before it.
    bench.write(at_work, skipped(PAGE_WATCH, "2026-12-01 08:30"))
    bench.ran(at_work, "job")

    found = bench.came_to()

    assert [(each.key, each.state) for each in found.occurrences] == [
        (late.key, "ok"),
        (watched.key, "failed"),
    ]
    assert [run.id for run in found.runs] == ["notes-run-3", "page-watch-run-1"]


def test_a_time_that_was_refused_is_a_jobs_newest_so_that_you_are_told() -> None:
    bench = Bench(saved=store_of(NOTES))
    bench.ended(claimed(NOTES, "2026-12-01 07:00"), "ok")
    refused = claimed(NOTES, "2026-12-01 08:00")
    bench.write(refused)
    bench.move(refused, "refused", ENDED)
    found = bench.came_to()
    assert [(each.key, each.state) for each in found.occurrences] == [
        (refused.key, "refused")
    ]
    assert found.runs == ()


def test_a_job_with_no_ended_run_has_none_and_one_not_saved_any_more_is_left_out() -> (
    None
):
    bench = Bench(saved=store_of(NOTES))
    bench.ended(claimed(PAGE_WATCH, "2026-12-01 08:30"), "ok")
    found = bench.came_to()
    assert (found.occurrences, found.runs) == ((), ())


def test_a_run_says_whether_you_have_seen_it_also_after_you_wrote_in_its_chat() -> None:
    bench = Bench(saved=store_of(NOTES))
    row = claimed(NOTES, "2026-12-01 08:00")
    bench.ended(row, "ok")
    assert [run.seen for run in bench.came_to().runs] == [False]
    # Your message starts a run of its own, which is not the job's.
    bench.ran(row, "message")
    bench.mark_seen(row, "notes-run-1")
    assert [(run.id, run.seen) for run in bench.came_to().runs] == [
        ("notes-run-1", True)
    ]
