"""Your jobs in the store's SQLite file: a row for each, and the one way it changes."""

import sqlite3
from dataclasses import replace
from typing import cast

from lamplighter.adapters.sqlite.change_store import insert_changes
from lamplighter.adapters.sqlite.deleted_things import set_aside
from lamplighter.adapters.sqlite.errors import damaged
from lamplighter.adapters.sqlite.link_store import set_links
from lamplighter.adapters.sqlite.transaction import read, write
from lamplighter.core.links_in_jobs import links_of_job
from lamplighter.ports import (
    ChangeWord,
    DeletedThing,
    Failure,
    JobPut,
    JobRemoval,
    JsonObject,
    SavedJob,
    Standing,
    ThingChange,
    ThingName,
    check_job_put,
    is_time_text,
    job_fields,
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

# A job that was removed is known by its changes, and one that was due by its
# runs, which may be older than the list of changes.
_USED_IDS = (
    "SELECT job_id FROM jobs UNION SELECT job_id FROM occurrences"
    " UNION SELECT thing_id FROM changes WHERE kind = 'job'"
)

# A check lives in its chat, so without that chat it is not there either. Nothing
# is written for it: the check is back as soon as its chat is.
_IS_THERE = (
    "setup ->> '$.watch' IS NULL OR EXISTS ("
    " SELECT 1 FROM events WHERE events.session_id = setup ->> '$.from_chat')"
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
                f" WHERE {_IS_THERE} ORDER BY made_at, job_id"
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

    async def keep_here(self, job_id: str, claimed_at: str) -> None | Failure:
        """Mark the job as kept on this Mac, for a run of it claimed at `claimed_at`."""
        if not is_time_text(claimed_at):
            text = f"{claimed_at} is not a time in the saved form."
            return invalid(text, _SOURCE)

        def body(c: sqlite3.Connection) -> None:
            setup = _setup_of(c, job_id)
            job = None if setup is None else job_from_json(setup)
            if job is None or job.kept_here or claimed_at <= (job.sent_out_at or ""):
                return
            kept = job_json(replace(job, kept_here=True))
            c.execute("UPDATE jobs SET setup = ? WHERE job_id = ?", (kept, job_id))

        return write(self._connection, _SOURCE, body)

    async def used_ids(self) -> frozenset[str] | Failure:
        """Give every id a job has or had, or that a run was ever due for."""
        rows = read(
            self._connection, _SOURCE, lambda c: c.execute(_USED_IDS).fetchall()
        )
        return rows if isinstance(rows, Failure) else frozenset(row[0] for row in rows)


def put_job(c: sqlite3.Connection, put: JobPut, at: str) -> Failure | None:
    """Save a checked setup inside a transaction the caller holds.

    Its links and the line of what changed are saved with it.
    """
    job, text = put.job, job_json(put.job)
    before: JsonObject | None = None
    if put.was is None:
        used = f"SELECT 1 FROM ({_USED_IDS}) WHERE job_id = ?"
        if c.execute(used, (job.id,)).fetchone() is not None:
            return _conflict("job_id_unused", f"The id {job.id} was used before.")
        c.execute(
            "INSERT INTO jobs (job_id, made_at, setup, standing, v)"
            " VALUES (?, ?, ?, NULL, 1)",
            (job.id, at, text),
        )
    else:
        found = _setup_of(c, job.id)
        if found is None or job_hash(found) != put.was:
            return _conflict("job_unchanged", f"The job {job.id} was changed since.")
        if found == text:
            return None
        before = job_fields(job_from_json(found))
        c.execute("UPDATE jobs SET setup = ? WHERE job_id = ?", (text, job.id))
    for links in links_of_job(job, at):
        set_links(c, links)
    what: ChangeWord = "made" if before is None else "changed"
    was, became = _that_changed(before, job_fields(job))
    name = ThingName("job", job.id)
    insert_changes(c, (ThingChange(name, what, at, put.by, was, became),))
    return None


def remove_job(c: sqlite3.Connection, removal: JobRemoval, at: str) -> Failure | None:
    """Put a job aside inside a transaction the caller holds, so it can come back.

    Its links go with it. Its changes stay as they are until it is emptied.
    """
    job_id = removal.job_id
    going_on = c.execute(_RUN_GOING_ON, (job_id, f"{SIGN_IN_NEEDED}:%")).fetchone()
    if going_on is not None:
        return _conflict("job_run_ended", f"A run of the job {job_id} is going on.")
    setup = _setup_of(c, job_id)
    if setup is None:
        return None
    job, name = job_from_json(setup), ThingName("job", job_id)
    page: JsonObject = {} if removal.page is None else {"page": removal.page}
    # A check comes back only while its chat is there.
    chat: JsonObject = {} if job.watch is None else {"chat": job.from_chat}
    kept = {**page, **chat}
    set_aside(c, DeletedThing(name, job.name, job.kept_here, at, kept=kept))
    insert_changes(c, (ThingChange(name, "deleted", at, removal.by, None, None),))
    return None


def _setup_of(c: sqlite3.Connection, job_id: str) -> str | None:
    row = c.execute("SELECT setup FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    return None if row is None else row[0]


def _that_changed(
    before: JsonObject | None, after: JsonObject
) -> tuple[JsonObject | None, JsonObject]:
    # The fields that differ, as they were and as they are. One that a side
    # does not have is left out there.
    if before is None:
        return None, after
    moved = [
        key for key in before.keys() | after.keys() if before.get(key) != after.get(key)
    ]
    return (
        {key: before[key] for key in moved if key in before},
        {key: after[key] for key in moved if key in after},
    )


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
