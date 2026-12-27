"""Reads what a job is, from the jobs in force and the ledger of their runs."""

from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.core import Deleted, JobsReading, Thing
from lamplighter.ports import (
    Failure,
    JobLedger,
    RowsQuery,
    ThingName,
    job_from_json,
    job_hash,
    job_json,
)

# How many of a deleted job's rows are read for whether it was private.
_ROWS_READ = 200


@dataclass(frozen=True)
class JobReader:
    """Reads the jobs in force, and tells a deleted one from its runs."""

    reading: Callable[[], JobsReading]
    ledger: JobLedger

    async def __call__(self, name: ThingName) -> Thing | Deleted | None | Failure:
        """Give the job, titled by its id, which is its only name.

        A job deleted before it was ever due left no trace, so it gives None.
        """
        reading = self.reading()
        in_force = reading.in_force
        for job in () if in_force is None else in_force.jobs:
            if in_force is not None and job.id == name.id:
                version = job_hash(job_json(job, in_force.zone))
                return Thing(name, job.id, job.private, job.outside, version)
        if in_force is None and reading.problem is not None:
            # Without the file, a job that is still there would read as deleted.
            return Failure("unavailable", "none", reading.problem, "jobs.toml")
        return await self._deleted(name)

    async def _deleted(self, name: ThingName) -> Deleted | None | Failure:
        rows = await self.ledger.page(RowsQuery(job_id=name.id, limit=_ROWS_READ))
        if isinstance(rows, Failure):
            return rows
        if not rows:
            return None
        # One it was private in is enough, and rows not read may be such ones.
        private = len(rows) == _ROWS_READ or any(
            job_from_json(row.job_json)[0].private for row in rows
        )
        return Deleted(name, private)
