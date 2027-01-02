"""The ledger's row of a job's run by hand, as an act saves it.

`job.run_now` saves one, and so does any other act that starts a job by
hand. Each takes the row's key from the job's rows by hand, so two runs
asked for in one second take two seconds and a key is written once.
"""

from datetime import datetime

from lamplighter.app.check_hashes import check_hashes, file_bytes
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.kept_here import starts_here
from lamplighter.app.link.saved_job import job_with_a_page
from lamplighter.core import by_hand_row
from lamplighter.core.job_kept import row_kept_here
from lamplighter.core.reply_places import row_that_reaches_you
from lamplighter.ports import (
    Failure,
    OccurrenceRow,
    RowsQuery,
    SavedJob,
    ScheduledJob,
    utc_text,
)
from lamplighter.ports.owner_link import PAGE, Refusal


async def run_by_hand(
    context: LinkContext, job_id: str, now: datetime
) -> OccurrenceRow | Refusal | Failure:
    """Give the `running` row of a run by hand of the job, due at `now`.

    It is due at the second of `now`, or the next second no row by hand of
    the job has. It keeps the hash of each check and wake test file the
    job names, as a tick's claim does, so the tick starts it with every
    check a scheduled row gets, and is kept on this Mac by the same rule. A
    job that is not there is `no_such`. The caller saves the row in its act's
    change, with any hold it needs.
    """
    parts = context.own.get(JobsParts)
    found = await job_with_a_page(parts, job_id)
    if not isinstance(found, SavedJob):
        return found
    return await row_by_hand(context, found.job, now)


async def row_by_hand(
    context: LinkContext, job: ScheduledJob, now: datetime
) -> OccurrenceRow | Failure:
    """Give the row of a run by hand of `job` as it is given, due at `now`.

    It is `run_by_hand` for a job that the same act saves with a change.
    """
    parts = context.own.get(JobsParts)
    taken = await _keys_from(parts, job.id, now)
    if isinstance(taken, Failure):
        return taken
    here = await starts_here(context, job.model)
    if isinstance(here, Failure):
        return here
    hashes = check_hashes(parts.folder, (job,), file_bytes)
    paired = context.settings.held.get().telegram_user_id is not None
    row = row_that_reaches_you(by_hand_row(job, hashes, now, taken), paired)
    return row_kept_here(row, here)


async def _keys_from(
    parts: JobsParts, job_id: str, now: datetime
) -> set[str] | Failure:
    # The keys of the job's rows due from this second on. The tick claims
    # a row only once it is due, so these are rows by hand, the ones a new
    # row by hand could meet.
    start = utc_text(now.replace(microsecond=0))
    rows = await parts.ledger.page(RowsQuery(job_id=job_id, start=start, limit=PAGE))
    if isinstance(rows, Failure):
        return rows
    return {row.key for row in rows}
