"""Your jobs in the store's SQLite file: a row for each, and the one way it changes."""

import sqlite3
from typing import cast

from lamplighter.adapters.sqlite.errors import damaged
from lamplighter.adapters.sqlite.transaction import read, write
from lamplighter.ports import (
    Failure,
    JobPut,
    SavedJob,
    Standing,
    check_job_put,
    is_time_text,
    job_from_json,
    job_hash,
    job_json,
    standing_from_json,
    standing_json,
    standing_problem,
)
from lamplighter.ports.event_check import invalid
from lamplighter.ports.job_ledger import SIGN_IN_NEEDED

_SOURCE = "JobStore/sqlite"
# A run going on: any row not settled, but for one that waits for a sign-in
# with nothing in its session yet.
_RUN_GOING_ON = (
    "SELECT 1 FROM occurrences WHERE job_id = ?"
    " AND (state = 'running' OR (state = 'waiting' AND ("
    " coalesce(reason, '') NOT LIKE ? OR EXISTS ("
    " SELECT 1 FROM events WHERE events.session_id = occurrences.session_id))))"
    " LIMIT 1"
)


class SqliteJobStore:
    """Keeps your jobs in the `jobs` table. Satisfies JobStore.

    An act of yours changes a job through the act store, which calls the same
    functions inside its own transaction.
    """

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read and write through `connection`."""
        self._connection = connection

    async def all(self) -> tuple[SavedJob, ...] | Failure:
        """Give every job, oldest first."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(
                "SELECT job_id, made_at, setup, standing FROM jobs"
                " ORDER BY made_at, job_id"
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        jobs: list[SavedJob] = []
        for row in rows:
            job = _saved_job(row)
            if isinstance(job, Failure):
                return job
            jobs.append(job)
        return tuple(jobs)

    async def put(self, put: JobPut, at: str) -> None | Failure:
        """Save a setup as decided at `at`."""
        refused = check_job_put(put, _SOURCE)
        if refused is None and not is_time_text(at):
            refused = invalid(f"{at} is not a time in the saved form.", _SOURCE)
        if refused is not None:
            return refused
        return write(self._connection, _SOURCE, lambda c: put_job(c, put, at))

    async def remove(self, job_id: str) -> None | Failure:
        """Take a job away."""
        return write(self._connection, _SOURCE, lambda c: remove_job(c, job_id))

    async def stand(self, job_id: str, standing: Standing) -> None | Failure:
        """Save where a job stands, as one of its runs wrote it."""
        problem = standing_problem(standing)
        if problem is not None:
            return invalid(problem, _SOURCE)

        def body(c: sqlite3.Connection) -> None:
            c.execute(
                "UPDATE jobs SET standing = ? WHERE job_id = ? AND ("
                " standing IS NULL OR standing ->> '$.due_at' <= ?)",
                (standing_json(standing), job_id, standing.due_at),
            )

        return write(self._connection, _SOURCE, body)

    async def used_ids(self) -> frozenset[str] | Failure:
        """Give every id a job has, or that a run was ever due for."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(
                "SELECT job_id FROM jobs UNION SELECT job_id FROM occurrences"
            ).fetchall(),
        )
        return rows if isinstance(rows, Failure) else frozenset(row[0] for row in rows)


def put_job(c: sqlite3.Connection, put: JobPut, at: str) -> Failure | None:
    """Save a checked setup inside a transaction the caller holds."""
    text = job_json(put.job)
    if put.was is None:
        used = c.execute(
            "SELECT job_id FROM jobs WHERE job_id = :id"
            " UNION SELECT job_id FROM occurrences WHERE job_id = :id",
            {"id": put.job.id},
        ).fetchone()
        if used is not None:
            return _conflict("job_id_unused", f"The id {put.job.id} was used before.")
        c.execute(
            "INSERT INTO jobs (job_id, made_at, setup, standing, v)"
            " VALUES (?, ?, ?, NULL, 1)",
            (put.job.id, at, text),
        )
        return None
    found = c.execute(
        "SELECT setup FROM jobs WHERE job_id = ?", (put.job.id,)
    ).fetchone()
    if found is None or job_hash(found[0]) != put.was:
        return _conflict("job_unchanged", f"The job {put.job.id} was changed since.")
    c.execute("UPDATE jobs SET setup = ? WHERE job_id = ?", (text, put.job.id))
    return None


def remove_job(c: sqlite3.Connection, job_id: str) -> Failure | None:
    """Take a job away inside a transaction the caller holds."""
    going_on = c.execute(_RUN_GOING_ON, (job_id, f"{SIGN_IN_NEEDED}:%")).fetchone()
    if going_on is not None:
        return _conflict("job_run_ended", f"A run of the job {job_id} is going on.")
    c.execute("DELETE FROM jobs WHERE job_id = ?", (job_id,))
    return None


def _saved_job(row: tuple[object, ...]) -> SavedJob | Failure:
    job_id, made_at, setup, standing = cast(tuple[str, str, str, str | None], row)
    try:
        job = job_from_json(setup)
        stands = None if standing is None else standing_from_json(standing)
    except (ValueError, KeyError, TypeError):
        return damaged(f"The job {job_id} does not read as one.", _SOURCE)
    return SavedJob(job, made_at, stands)


def _conflict(check: str, message: str) -> Failure:
    return Failure(
        kind="conflict",
        effect="none",
        message=message,
        source=_SOURCE,
        detail={"check": check},
    )
