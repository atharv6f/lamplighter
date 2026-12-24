"""The fake's jobs: what the app sees from each read and act of `jobs`."""

import asyncio

from lamplighter.ports import job_hash, job_json
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ActivityBoardParams,
    ActivityBoardReturns,
    JobDayParams,
    JobDayReturns,
    JobGetParams,
    JobGetReturns,
    JobListParams,
    JobListReturns,
    JobPauseParams,
    JobResumeParams,
    JobRunNowParams,
    JobRunNowReturns,
    JobRunsParams,
    JobRunsReturns,
    JobSkipParams,
    JobUseParams,
    JobUseReturns,
)
from tests.owner_link.fake import FakeService
from tests.owner_link.fake_jobs import made_up_jobs


def answer(service: FakeService, call: str, params: object) -> object:
    """Give what the fake's handler of `call` answers to `params`."""

    async def asked() -> object:
        return await service.handlers[call](params)

    return asyncio.run(asked())


def listed(service: FakeService) -> JobListReturns:
    found = answer(service, "job.list", JobListParams())
    assert isinstance(found, JobListReturns)
    return found


def test_the_list_holds_two_jobs_and_its_mark_moves_with_a_skip() -> None:
    service = FakeService()
    first = listed(service)
    assert [job.id for job in first.jobs] == ["morning-notes", "page-watch"]
    # The clock starts at 07:35:12, so the next half hour is 08:00.
    skip = JobSkipParams(
        job="page-watch", at="2026-11-26T08:00:00.000Z", request_id="r1"
    )
    answer(service, "job.skip", skip)
    answer(service, "job.skip", skip)
    assert listed(service).rev != first.rev
    assert service.world.changes == [{"job_skipped": "page-watch"}]


def test_a_job_shows_its_next_five_times_and_a_skip_among_them() -> None:
    service = FakeService()
    at = "2026-11-26T08:30:00.000Z"
    answer(service, "job.skip", JobSkipParams(job="page-watch", at=at, request_id="r1"))
    found = answer(service, "job.get", JobGetParams(job="page-watch"))
    assert isinstance(found, JobGetReturns) and found.if_resumed is None
    assert [(due.at, due.skipped) for due in found.upcoming] == [
        ("2026-11-26T08:00:00.000Z", False),
        (at, True),
        ("2026-11-26T09:00:00.000Z", False),
        ("2026-11-26T09:30:00.000Z", False),
        ("2026-11-26T10:00:00.000Z", False),
    ]


def test_a_pause_and_a_resume_each_move_the_position_once() -> None:
    service = FakeService()
    pause = JobPauseParams(job="morning-notes", request_id="r1")
    answer(service, "job.pause", pause)
    answer(service, "job.pause", pause)
    paused = answer(service, "job.get", JobGetParams(job="morning-notes"))
    assert isinstance(paused, JobGetReturns) and paused.if_resumed is not None
    assert paused.upcoming == () and paused.if_resumed.never_ran
    assert paused.if_resumed.paused_since == "2026-11-26T07:35:12.345Z"
    job = next(one for one in listed(service).jobs if one.id == "morning-notes")
    resume = JobResumeParams(
        job="morning-notes", job_hash=job.job_hash, request_id="r2"
    )
    answer(service, "job.resume", resume)
    answer(service, "job.resume", resume)
    assert service.world.changes == [
        {"job_paused": "morning-notes"},
        {"job_resumed": "morning-notes"},
    ]


def test_a_resume_of_a_job_you_saw_otherwise_is_refused() -> None:
    service = FakeService()
    answer(service, "job.pause", JobPauseParams(job="page-watch", request_id="r1"))
    shown = job_hash(job_json(made_up_jobs().jobs[1], "UTC"))
    resume = JobResumeParams(job="page-watch", job_hash=shown, request_id="r2")
    refused = answer(service, "job.resume", resume)
    assert isinstance(refused, Refusal) and refused.reason == "changed_since_shown"


def test_a_run_by_hand_shows_in_the_runs_and_on_its_day() -> None:
    service = FakeService()
    ran = answer(
        service, "job.run_now", JobRunNowParams(job="page-watch", request_id="r1")
    )
    assert isinstance(ran, JobRunNowReturns) and ran.occurrence.key.endswith("#by_hand")
    runs = answer(service, "job.runs", JobRunsParams(job="page-watch"))
    assert isinstance(runs, JobRunsReturns)
    assert runs.occurrences == (ran.occurrence,)
    day = answer(service, "job.day", JobDayParams(day="2026-11-26"))
    assert isinstance(day, JobDayReturns) and day.occurrences == (ran.occurrence,)
    assert day.upcoming[0].at == "2026-11-26T08:00:00.000Z"


def test_the_board_shows_each_job_s_next_time() -> None:
    service = FakeService()
    board = answer(service, "activity.board", ActivityBoardParams(day="2026-11-26"))
    assert isinstance(board, ActivityBoardReturns)
    # Each job's next time: the half-hourly one's today, the other's tomorrow.
    assert [(due.job.job, due.at) for due in board.up_next] == [
        ("page-watch", "2026-11-26T08:00:00.000Z"),
        ("morning-notes", "2026-11-27T07:30:00.000Z"),
    ]
    assert board.done == ()


def test_a_job_s_use_is_three_made_up_runs() -> None:
    service = FakeService()
    used = answer(service, "job.use", JobUseParams(job="morning-notes"))
    assert isinstance(used, JobUseReturns)
    assert (used.counted, used.most.steps, used.typical.steps, used.unpriced) == (
        3,
        6,
        5,
        1,
    )


def test_a_job_that_is_not_in_force_is_not_found() -> None:
    service = FakeService()
    for call, params in [
        ("job.get", JobGetParams(job="tea")),
        ("job.use", JobUseParams(job="tea")),
        ("job.run_now", JobRunNowParams(job="tea", request_id="r1")),
        ("job.pause", JobPauseParams(job="tea", request_id="r2")),
    ]:
        refused = answer(service, call, params)
        assert isinstance(refused, Refusal) and refused.reason == "no_such", call
    assert service.world.changes == []
