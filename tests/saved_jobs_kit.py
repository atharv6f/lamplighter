"""A store that holds the jobs a test gives it, and a job read back from one."""

import asyncio
import sqlite3
import tempfile
from pathlib import Path

from lamplighter.adapters.sqlite import SqliteJobStore
from lamplighter.ports import AtTimes, Failure, JobPut, SavedJob, ScheduledJob, Standing
from scripts.made_up_jobs import saved_in, set_jobs
from tests.sqlite.helpers import opened
from tests.watch_kit import begin_chat


class NoJobs:
    """A store with no job in it, which any thread may read. Satisfies JobStore."""

    async def all(self) -> tuple[SavedJob, ...] | Failure:
        return ()

    async def used_ids(self) -> frozenset[str] | Failure:
        return frozenset()

    async def put(self, put: JobPut, at: str) -> None | Failure:
        raise AssertionError("this test saves no job")

    async def stand(self, job_id: str, standing: Standing) -> None | Failure:
        raise AssertionError("this test runs no job")

    async def keep_here(self, job_id: str, claimed_at: str) -> None | Failure:
        raise AssertionError("this test runs no job")


def store_of(*jobs: ScheduledJob) -> SqliteJobStore:
    """Give a store of its own that holds these jobs, on a file no test looks at."""
    with tempfile.TemporaryDirectory() as folder:
        # The file is unlinked while it is open, so nothing is left behind.
        connection = opened(Path(folder) / "state.db")
        for chat in {job.from_chat for job in jobs if job.watch is not None}:
            # A check is there only as long as its chat.
            begin_chat(connection, chat or "")
        asyncio.run(set_jobs(connection, jobs))
    return SqliteJobStore(connection)


def jobs_saved(folder: Path) -> tuple[ScheduledJob, ...]:
    """Give the jobs of the store in `folder` as they are saved now."""
    connection = opened(folder / "state.db")
    try:
        return jobs_on(connection)
    finally:
        connection.close()


def jobs_on(connection: sqlite3.Connection) -> tuple[ScheduledJob, ...]:
    """Give every job as it is saved now."""
    return tuple(each.job for each in asyncio.run(saved_in(connection)))


def job_saved(connection: sqlite3.Connection, job_id: str) -> ScheduledJob:
    """Give one job as it is saved now."""
    return next(job for job in jobs_on(connection) if job.id == job_id)


def day_times(job: ScheduledJob) -> AtTimes:
    """Give the times of day and the days of a job with that one start, or none."""
    match job.starts:
        case (AtTimes() as only,):
            return only
        case _:
            return AtTimes((), ())
