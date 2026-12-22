"""What a job's newest runs used, over the owner link, so its limits can be fitted.

The read walks the job's rows of the run ledger, newest first, until it has
the runs it was asked for. The looks and the skips it counts are those of
the same rows, so all its numbers cover the same stretch of time.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.core.link import RunUse, runs_used, use_sums
from lamplighter.ports import (
    NOTHING_NEW,
    WAKE_CHECKED,
    Failure,
    OccurrenceRow,
    RowsQuery,
)
from lamplighter.ports.owner_link import PAGE, Refusal, refusal
from lamplighter.ports.owner_records import JobUseParams, JobUseReturns

# Runs added up when the call does not say: enough for a middle that one
# odd run does not move, few enough to follow a change of the job.
_RUNS_BY_DEFAULT = 20


@dataclass
class _Walk:
    # What the rows walked so far hold.
    used: list[RunUse]
    first_looks: int = 0
    nothing_new: int = 0


async def job_use(
    context: LinkContext, params: JobUseParams
) -> JobUseReturns | Refusal | Failure:
    """Give the most and the middle of what a job's newest ended runs used.

    A job with no ended run gives zeros. A job that is not in the file any
    more still has its rows, so its runs are still counted.
    """
    wanted = _RUNS_BY_DEFAULT if params.runs is None else params.runs
    if not 1 <= wanted <= PAGE:
        return refusal("bad_request", f"runs: must be from 1 to {PAGE}.")
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    walk = await _walk(context, params.job, wanted)
    if isinstance(walk, Failure):
        return walk
    counted = walk.used[:wanted]
    sums = use_sums(counted)
    return JobUseReturns(
        counted=len(counted),
        most=sums.most,
        typical=sums.typical,
        unpriced=sums.unpriced,
        first_looks=walk.first_looks,
        nothing_new=walk.nothing_new,
        at_pos=at_pos,
    )


async def _walk(context: LinkContext, job_id: str, wanted: int) -> _Walk | Failure:
    # A page of rows at a time, newest first, until enough runs are found
    # or the job's rows run out.
    ledger = context.own.get(JobsParts).ledger
    walk = _Walk(used=[])
    older_than: tuple[str, str] | None = None
    while len(walk.used) < wanted:
        page = await ledger.page(
            RowsQuery(job_id=job_id, older_than=older_than, limit=PAGE)
        )
        if isinstance(page, Failure):
            return page
        for row in page:
            added = await _add_row(context, walk, row)
            if isinstance(added, Failure):
                return added
            if len(walk.used) >= wanted:
                return walk
        if len(page) < PAGE:
            return walk
        older_than = (page[-1].due_at, page[-1].key)
    return walk


async def _add_row(
    context: LinkContext, walk: _Walk, row: OccurrenceRow
) -> None | Failure:
    if row.reason == NOTHING_NEW:
        walk.nothing_new += 1
    if row.session_id is None:
        return None
    events = await context.log.read(row.session_id, 0)
    if isinstance(events, Failure):
        return events
    walk.first_looks += sum(1 for event in events if event.type == WAKE_CHECKED)
    used = runs_used(events)
    if isinstance(used, Failure):
        return used
    walk.used.extend(used)
    return None


READS: Mapping[str, ReadHandler] = {"job.use": job_use}
