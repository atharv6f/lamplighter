"""What each job last came to, over the owner link, for the page of all jobs.

It is a read of its own and no part of `job.list`: that list is read again
each time its mark is worked out, and finding a job's run reads its session.
"""

from collections.abc import Mapping

from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.job_runs import occurrence_now
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.ports import Failure, OccurrenceState, RowsQuery
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_records import JobNewestParams, JobNewestReturns

# The states of a time whose run ended. One that was refused, skipped or closed
# unanswered came to nothing, so what the job said before still stands.
_CAME_TO_SOMETHING: tuple[OccurrenceState, ...] = ("ok", "failed", "delivery_failed")


async def job_newest(
    context: LinkContext, params: JobNewestParams
) -> JobNewestReturns | Failure:
    """Give the newest time of each job whose run ended, with that run."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    parts = context.own.get(JobsParts)
    saved = await parts.saved.all()
    if isinstance(saved, Failure):
        return saved
    occurrences: list[records.Occurrence] = []
    runs: list[records.Run] = []
    for each in saved:
        query = RowsQuery(job_id=each.job.id, states=_CAME_TO_SOMETHING, limit=1)
        rows = await parts.ledger.page(query)
        if isinstance(rows, Failure):
            return rows
        for row in rows:
            found = await occurrence_now(context, row)
            if isinstance(found, Failure):
                return found
            occurrence, run = found
            occurrences.append(occurrence)
            if run is not None:
                runs.append(run)
    return JobNewestReturns(
        occurrences=tuple(occurrences), runs=tuple(runs), at_pos=at_pos
    )


READS: Mapping[str, ReadHandler] = {"job.newest": job_newest}
