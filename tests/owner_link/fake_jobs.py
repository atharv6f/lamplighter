"""The capability `jobs` on the fake service: two made-up jobs and what you do to them.

The fake holds the jobs in memory, worked out by the service's own
code, so the records, due times and marks have the service's shape. A
run by hand is saved as a row that stays running, as no run starts here.
Each job's use is the same made-up three runs. The fake sends no
challenge, so each act is done at once, and a job you saw otherwise is
refused, as the service refuses it.
"""

import dataclasses
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from lamplighter.core import by_hand_row
from lamplighter.core.job_change import ended, paused_from, turned_on
from lamplighter.core.job_state import job_state
from lamplighter.core.link import (
    RunUse,
    due_times,
    job_record,
    job_runs_mark,
    jobs_mark,
    next_times,
    occurrence_record,
    use_sums,
)
from lamplighter.ports import (
    JobSkip,
    OccurrenceRow,
    SavedJob,
    ScheduledJob,
    ToldLine,
    job_hash,
    job_json,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    ActivityBoardParams,
    ActivityBoardReturns,
    DueTime,
    JobDayParams,
    JobDayReturns,
    JobEndParams,
    JobEndReturns,
    JobGetParams,
    JobGetReturns,
    JobKeepOnParams,
    JobKeepOnReturns,
    JobListParams,
    JobListReturns,
    JobNewestParams,
    JobNewestReturns,
    JobPauseParams,
    JobPauseReturns,
    JobResumeParams,
    JobResumeReturns,
    JobRunNowParams,
    JobRunNowReturns,
    JobRunsParams,
    JobRunsReturns,
    JobSkipParams,
    JobSkipReturns,
    JobUseParams,
    JobUseReturns,
    JobWatchAgainParams,
    JobWatchAgainReturns,
    ResumeFacts,
)
from tests.schedule_kit import job

if TYPE_CHECKING:
    from tests.owner_link.fake import FakeService, Handler

NO_SUCH_JOB = "No job has that id."
CHANGED = "The job changed since you saw it. Look again."
# What each job's last three runs used: steps, seconds, millionths of a dollar.
_USED = (RunUse(4, 30, 2_000), RunUse(6, 45, 3_500), RunUse(5, 38, None))
# When each of the made-up jobs was saved.
MADE_AT = "2026-11-01T00:00:00.000Z"
_DAY = timedelta(days=1)


def made_up_jobs() -> tuple[ScheduledJob, ...]:
    """Give the fake's jobs: one job each morning, one every half hour."""
    notes = dataclasses.replace(
        job("morning-notes", times=("07:30",)),
        told=(ToldLine("Read my made-up notes."),),
    )
    watch = dataclasses.replace(
        job("page-watch", every_minutes=30), told=(ToldLine("Look at a made-up page."),)
    )
    return notes, watch


def jobs_calls(service: "FakeService") -> Mapping[str, "Handler"]:
    """Give the fake's handler of each call of `jobs`."""
    return _Jobs(service).handlers()


NOT_A_CHECK = "That job is no check."


class _Jobs:
    # The jobs, the skips and the runs by hand, held between calls.

    def __init__(self, service: "FakeService") -> None:
        self.world = service.world
        self.jobs = made_up_jobs()
        self.skips: list[JobSkip] = []
        self.rows: list[OccurrenceRow] = []

    def handlers(self) -> Mapping[str, "Handler"]:
        return {
            "job.list": self.list,
            "job.get": self.get,
            "job.runs": self.runs,
            "job.newest": self.newest,
            "job.day": self.day,
            "activity.board": self.board,
            "job.use": self.use,
            "job.run_now": self.run_now,
            "job.skip": self.skip,
            "job.pause": self.pause,
            "job.end": self.end,
            "job.keep_on": self.keep_on,
            "job.watch_again": self.watch_again,
            "job.resume": self.resume,
        }

    def at_pos(self) -> int:
        return len(self.world.changes)

    def find(self, job_id: str) -> ScheduledJob | None:
        return next((one for one in self.jobs if one.id == job_id), None)

    def skipped(self) -> set[tuple[str, str]]:
        return {(skip.job_id, skip.due_at) for skip in self.skips}

    def due(
        self, jobs: Sequence[ScheduledJob], start: datetime, end: datetime
    ) -> tuple[DueTime, ...]:
        return due_times(jobs, start, end, self.skipped())

    def changed(self, job_id: str, how: str) -> None:
        # Each act that changes something moves the position once.
        self.world.changes.append({how: job_id})

    async def list(self, params: JobListParams) -> JobListReturns:
        now = self.world.clock.now()
        saved = [SavedJob(one, MADE_AT) for one in self.jobs]
        found = tuple(job_record(one, None, now) for one in saved)
        return JobListReturns(
            jobs=found,
            drafts=(),
            rev=jobs_mark(found, (), self.skips),
            at_pos=self.at_pos(),
        )

    async def get(self, params: JobGetParams) -> JobGetReturns | Refusal:
        found = self.find(params.job)
        if found is None:
            return refusal("no_such", NO_SUCH_JOB)
        now = self.world.clock.now()
        resumed = None
        if job_state(found, now) != "on":
            never = not any(row.job_id == found.id for row in self.rows)
            resumed = ResumeFacts(
                paused_since=found.paused_at, changed=(), never_ran=never
            )
        return JobGetReturns(
            job=job_record(SavedJob(found, MADE_AT), None, now),
            upcoming=self.due((found,), now, now + timedelta(days=31))[:5],
            if_resumed=resumed,
            at_pos=self.at_pos(),
        )

    async def runs(self, params: JobRunsParams) -> JobRunsReturns:
        rows = [
            row
            for row in reversed(self.rows)
            if params.job in (None, row.job_id)
            and (params.states is None or row.state in params.states)
        ]
        return JobRunsReturns(
            occurrences=tuple(occurrence_record(row, None, 0) for row in rows),
            runs=(),
            rev=job_runs_mark(len(self.rows), [(row, None) for row in self.rows]),
            at_pos=self.at_pos(),
        )

    async def newest(self, params: JobNewestParams) -> JobNewestReturns:
        # Its only runs are those you start by hand, and none of them ends.
        del params
        return JobNewestReturns(occurrences=(), runs=(), at_pos=self.at_pos())

    async def day(self, params: JobDayParams) -> JobDayReturns:
        start = datetime.fromisoformat(params.day).replace(tzinfo=UTC)
        now = self.world.clock.now()
        on_day = [row for row in self.rows if row.due_at.startswith(params.day)]
        return JobDayReturns(
            occurrences=tuple(occurrence_record(row, None, 0) for row in on_day),
            upcoming=self.due(self.jobs, max(start, now), start + _DAY),
            at_pos=self.at_pos(),
        )

    async def board(self, params: ActivityBoardParams) -> ActivityBoardReturns:
        del params
        # As the service: each job's next time, whatever the day.
        now = self.world.clock.now()
        return ActivityBoardReturns(
            up_next=next_times(self.jobs, now, self.skipped()),
            running=(),
            needs_you=(),
            done=(),
            did_not_run=(),
            at_pos=self.at_pos(),
        )

    async def use(self, params: JobUseParams) -> JobUseReturns | Refusal:
        if self.find(params.job) is None:
            return refusal("no_such", NO_SUCH_JOB)
        sums = use_sums(_USED[: params.runs or len(_USED)])
        return JobUseReturns(
            counted=min(params.runs or len(_USED), len(_USED)),
            most=sums.most,
            typical=sums.typical,
            unpriced=sums.unpriced,
            first_looks=0,
            nothing_new=0,
            at_pos=self.at_pos(),
        )

    async def run_now(self, params: JobRunNowParams) -> JobRunNowReturns | Refusal:
        found = self.find(params.job)
        if found is None:
            return refusal("no_such", NO_SUCH_JOB)
        now = self.world.clock.now()
        taken = {row.key for row in self.rows if row.job_id == found.id}
        row = by_hand_row(found, {}, now, taken)
        self.rows.append(row)
        self.changed(found.id, "job_run_by_hand")
        return JobRunNowReturns(
            occurrence=occurrence_record(row, None, 0), at_pos=self.at_pos()
        )

    async def skip(self, params: JobSkipParams) -> JobSkipReturns | Refusal:
        if self.find(params.job) is None:
            return refusal("no_such", NO_SUCH_JOB)
        if (params.job, params.at) not in self.skipped():
            self.skips.append(JobSkip(params.job, params.at))
            self.changed(params.job, "job_skipped")
        return JobSkipReturns(at_pos=self.at_pos())

    async def pause(self, params: JobPauseParams) -> JobPauseReturns | Refusal:
        found = self.find(params.job)
        if found is None:
            return refusal("no_such", NO_SUCH_JOB)
        paused = paused_from(found, self.world.clock.now(), params.until)
        if paused != found:
            self.swap(paused)
            self.changed(found.id, "job_paused")
        return JobPauseReturns(at_pos=self.at_pos())

    async def end(self, params: JobEndParams) -> JobEndReturns | Refusal:
        found = self.find(params.job)
        if found is None:
            return refusal("no_such", NO_SUCH_JOB)
        over = ended(found, self.world.clock.now())
        if over != found:
            self.swap(over)
            self.changed(found.id, "job_ended")
        return JobEndReturns(at_pos=self.at_pos())

    async def keep_on(self, params: JobKeepOnParams) -> JobKeepOnReturns | Refusal:
        found = self.find(params.job)
        if found is None:
            return refusal("no_such", NO_SUCH_JOB)
        words = None if found.until is None else found.until.words
        if words != params.words:
            return refusal("changed_since_shown", CHANGED)
        if words != found.kept_on:
            self.swap(dataclasses.replace(found, kept_on=words))
            self.changed(found.id, "job_kept_on")
        return JobKeepOnReturns(at_pos=self.at_pos())

    async def watch_again(
        self, params: JobWatchAgainParams
    ) -> JobWatchAgainReturns | Refusal:
        found = self.find(params.job)
        if found is None:
            return refusal("no_such", NO_SUCH_JOB)
        if found.watch is None:
            return refusal("bad_job", NOT_A_CHECK)
        on = turned_on(found, self.world.clock.now())
        if on != found:
            self.swap(on)
            self.changed(found.id, "job_resumed")
        return JobWatchAgainReturns(at_pos=self.at_pos())

    async def resume(self, params: JobResumeParams) -> JobResumeReturns | Refusal:
        found = self.find(params.job)
        if found is None:
            return refusal("no_such", NO_SUCH_JOB)
        now = self.world.clock.now()
        if job_state(found, now) == "on":
            return JobResumeReturns(at_pos=self.at_pos())
        if job_hash(job_json(found)) != params.job_hash:
            return refusal("changed_since_shown", CHANGED)
        self.swap(turned_on(found, now))
        self.changed(found.id, "job_resumed")
        return JobResumeReturns(at_pos=self.at_pos())

    def swap(self, changed: ScheduledJob) -> None:
        self.jobs = tuple(changed if one.id == changed.id else one for one in self.jobs)
