"""Jobs written as a short text, saved into a store by a script or a test.

No command saves a job: you set one up in a chat or in the app. A script
that measures a job, or a test, has nobody to do that, so it saves the job
the way the service would.
"""

import asyncio
import json
import sqlite3
import tomllib
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from lamplighter.adapters.sqlite import SqliteJobStore, open_database
from lamplighter.ports import (
    ByYou,
    Failure,
    JobPut,
    SavedJob,
    ScheduledJob,
    job_from_json,
    job_hash,
    job_json,
    micro_dollars,
)

# A made-up time for each job, a second apart, so the store keeps their order.
MADE_AT = "2026-11-01T00:00:{:02d}.000Z"
_PLACES = {"mac": "terminal", "phone": "telegram"}
_TIMEOUT_S = 5.0


def jobs_in(text: str) -> tuple[ScheduledJob, ...]:
    """Give the jobs of a TOML text: `zone`, then a `[[jobs]]` table for each.

    A table has the fields of a job with one start and one text: `times`,
    `every_minutes` or `once`, and `brief`. Raises ValueError for one that is
    no job.
    """
    held = tomllib.loads(text)
    return tuple(_job(table, held["zone"]) for table in held.get("jobs", []))


def write_jobs(folder: Path, jobs: str | Sequence[ScheduledJob]) -> None:
    """Make the store in `folder` hold exactly these jobs, made if it is not there.

    It opens the database for itself, so a service that runs on the store
    sees the jobs at its next tick.
    """
    listed = jobs_in(jobs) if isinstance(jobs, str) else tuple(jobs)

    def save() -> None:
        connection = open_database(folder / "state.db", _TIMEOUT_S)
        if isinstance(connection, Failure):
            raise RuntimeError(connection.message)
        try:
            asyncio.run(set_jobs(connection, listed))
        finally:
            connection.close()

    # In a thread of its own, as a caller may be inside a running loop.
    with ThreadPoolExecutor(1) as one:
        one.submit(save).result()


async def set_jobs(
    connection: sqlite3.Connection, jobs: Sequence[ScheduledJob]
) -> None:
    """Make the store hold exactly these jobs, new ones in this order.

    A job taken out leaves past the store's own check for a run going on, so
    a script can clean up whatever its run was doing.
    """
    store = SqliteJobStore(connection)
    before = {each.job.id: each.job for each in await saved_in(connection)}
    for gone in before.keys() - {job.id for job in jobs}:
        connection.execute("DELETE FROM jobs WHERE job_id = ?", (gone,))
    used = await store.used_ids()
    if isinstance(used, Failure):
        raise RuntimeError(used.message)
    for place, job in enumerate(jobs):
        old = before.get(job.id)
        if old == job:
            continue
        at = MADE_AT.format(place)
        if old is None and job.id in used:
            # A session of a script that runs again brings its own job back,
            # which the store refuses to anybody else.
            connection.execute(
                "INSERT INTO jobs (job_id, made_at, setup, standing, v)"
                " VALUES (?, ?, ?, NULL, 1)",
                (job.id, at, job_json(job)),
            )
            continue
        was = None if old is None else job_hash(job_json(old))
        saved = await store.put(JobPut(job, was, ByYou("a script")), at)
        if isinstance(saved, Failure):
            raise RuntimeError(saved.message)


async def saved_in(connection: sqlite3.Connection) -> tuple[SavedJob, ...]:
    """Give every job the store holds."""
    saved = await SqliteJobStore(connection).all()
    if isinstance(saved, Failure):
        raise RuntimeError(saved.message)
    return saved


def _job(table: dict[str, Any], zone: str) -> ScheduledJob:
    fields = {**table, "zone": zone}
    if "max_dollars" in fields:
        fields["max_micro_dollars"] = micro_dollars(fields.pop("max_dollars"))
    if "channel" in fields:
        fields["channel"] = _PLACES.get(fields["channel"], fields["channel"])
    # The reader of a job's older form, which had one start and one text.
    return job_from_json(json.dumps(fields))
