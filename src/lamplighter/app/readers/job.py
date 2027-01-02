"""Reads what a job is, from the saved jobs, their changes and their runs."""

from dataclasses import dataclass

from lamplighter.app.readers.gone import gone
from lamplighter.core import Deleted, Thing
from lamplighter.ports import (
    ChangeStore,
    DeletedStore,
    Failure,
    JobLedger,
    JobStore,
    RowsQuery,
    ThingName,
    job_from_json,
    job_hash,
    job_json,
)

# How many rows of a job deleted long ago are read for whether it was kept here.
_ROWS_READ = 200


@dataclass(frozen=True)
class JobReader:
    """Reads the saved jobs and the deleted ones.

    A job deleted before the store kept deleted things is known only from its
    runs and its changes.
    """

    saved: JobStore
    deleted: DeletedStore
    ledger: JobLedger
    changes: ChangeStore

    async def __call__(self, name: ThingName) -> Thing | Deleted | None | Failure:
        """Give the job, titled by its name."""
        saved = await self.saved.all()
        if isinstance(saved, Failure):
            return saved
        for each in saved:
            job = each.job
            if job.id == name.id:
                version = job_hash(job_json(job))
                return Thing(name, job.name, job.kept_here, job.outside, version)
        kept = await gone(self.deleted, name)
        return await self._deleted_long_ago(name) if kept is None else kept

    async def _deleted_long_ago(self, name: ThingName) -> Deleted | None | Failure:
        rows = await self.ledger.page(RowsQuery(job_id=name.id, limit=_ROWS_READ))
        if isinstance(rows, Failure):
            return rows
        if not rows:
            # Its changes don't say what it was, so it counts as kept here.
            changes = await self.changes.of(name)
            if isinstance(changes, Failure):
                return changes
            return Deleted(name, kept_here=True) if changes else None
        # One it was kept here in is enough, and rows not read may be such ones.
        kept_here = len(rows) == _ROWS_READ or any(
            job_from_json(row.job_json).kept_here for row in rows
        )
        return Deleted(name, kept_here)
