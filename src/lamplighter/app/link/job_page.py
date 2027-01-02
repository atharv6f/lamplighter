"""Laying out a job's page, and taking back one thing a job was told since its brief.

Each is one press on the job's page, and saves the job in one transaction with the
act. It holds only for the job as it was read: one that changed meanwhile is
refused, and nothing is written. `job.put_back` takes either back.
"""

from collections.abc import Mapping
from dataclasses import replace

from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Unchanged
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.saved_job import job_with_a_page
from lamplighter.core.job_told import without_place
from lamplighter.core.link import layout_of
from lamplighter.ports import (
    CLAIMS,
    ActChange,
    ByYou,
    Failure,
    JobPut,
    SavedJob,
    ScheduledJob,
    job_hash,
    job_json,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    JobArrangeParams,
    JobArrangeReturns,
    JobUntellParams,
    JobUntellReturns,
)

CHANGED = "The job changed since you saw it. Look again."
NOT_SO = "The page can't be laid out so: {}."
NO_SUCH_LINE = "The job wasn't told that. Look again."


async def job_arrange(
    context: LinkContext, params: JobArrangeParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan laying out the job's page, or giving it back the one a new job has."""
    found = await job_with_a_page(context.own.get(JobsParts), params.job)
    if not isinstance(found, SavedJob):
        return found
    layout = None if params.layout is None else layout_of(params.layout)
    if isinstance(layout, str):
        return refusal("bad_job", NOT_SO.format(layout))
    after = replace(found.job, layout=layout)
    if after == found.job:
        return Unchanged(JobArrangeReturns(at_pos=0))
    saved = _put(found.job, after, JobArrangeReturns(at_pos=0), client)
    return Plan(saved, state=job_hash(job_json(found.job)), shown=params.job_hash)


async def job_untell(
    context: LinkContext, params: JobUntellParams, client: str
) -> Plan | Refusal | Failure:
    """Plan taking back one line of what the job was told after its brief.

    Its check was made for all it was told, so it goes too, as with new words.
    """
    found = await job_with_a_page(context.own.get(JobsParts), params.job)
    if not isinstance(found, SavedJob):
        return found
    job = found.job
    if not 1 <= params.line < len(job.told):
        return refusal("bad_job", NO_SUCH_LINE)
    after = replace(job, told=without_place(job.told, params.line), check=CLAIMS)
    return Plan(
        _put(job, after, JobUntellReturns(at_pos=0), client),
        state=job_hash(job_json(job)),
        shown=params.job_hash,
    )


def _put(
    before: ScheduledJob, after: ScheduledJob, result: object, client: str
) -> Saved:
    return Saved(
        ActChange(put_job=JobPut(after, job_hash(job_json(before)), ByYou(client))),
        result,
        clash=refusal("changed_since_shown", CHANGED),
    )


ACTS: Mapping[str, ActRow] = {
    "job.arrange": ActRow(handler=job_arrange),
    "job.untell": ActRow(handler=job_untell),
}
