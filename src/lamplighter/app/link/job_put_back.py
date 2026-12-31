"""Putting a job back as it was before its last change, and giving it another model.

Each is one press on the job's page or in its chat, and saves the job in one
transaction with the act. It holds only for the job as it was read: one that a
chat changed meanwhile is refused, and nothing is written.
"""

from collections.abc import Mapping
from dataclasses import replace

from lamplighter.app.draft_in_use import version_now
from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Unchanged
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.drafts_shown import job_shown
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.kept_here import starts_here
from lamplighter.app.link.models import entries_of
from lamplighter.app.link.saved_job import saved_job
from lamplighter.core.job_kept import needs_your_yes, sent_out
from lamplighter.core.job_put_back import as_it_was, last_change
from lamplighter.core.job_settings import model_problem
from lamplighter.core.link import job_differences, save_lines
from lamplighter.ports import (
    ActChange,
    ByYou,
    Failure,
    JobPut,
    SavedJob,
    ScheduledJob,
    ThingName,
    job_hash,
    job_json,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    JobPutBackParams,
    JobPutBackReturns,
    JobUseModelParams,
    JobUseModelReturns,
)

CHANGED = "The job changed since you saw it. Look again."
NEVER_CHANGED = "Nothing about this job was changed, so there is nothing to undo."
NOT_SO = "The job can't be so: {}."
GOES_OUT = (
    "What this job has done stays on this Mac, and that model isn't on it. Say yes"
    " to send it there."
)
BACK_GOES_OUT = (
    "The job had a model that isn't on this Mac, and what it has done since stays"
    " here. Choose its model on its page first."
)


async def job_put_back(
    context: LinkContext, params: JobPutBackParams, client: str
) -> Plan | Refusal | Failure:
    """Plan putting back what the job's last change moved.

    It takes the stronger yes only where the job could then use or send to more
    than it may now.
    """
    parts = context.own.get(JobsParts)
    found = await saved_job(parts, params.job)
    if not isinstance(found, SavedJob):
        return found
    changes = await parts.changes.of(ThingName("job", params.job))
    if isinstance(changes, Failure):
        return changes
    last = last_change(changes)
    if last is None:
        return refusal("no_such", NEVER_CHANGED)
    was = as_it_was(found.job, last)
    if isinstance(was, str):
        return refusal("bad_job", NOT_SO.format(was))
    out = await _goes_out(context, was)
    if out:
        return out if isinstance(out, Failure) else refusal("goes_out", BACK_GOES_OUT)
    now = context.clock.now()
    before, after = (
        job_shown(parts.folder, replace(found, job=job), now)
        for job in (found.job, was)
    )
    differences = job_differences(before, after)
    return Plan(
        _put(found.job, was, JobPutBackReturns(at_pos=0), client),
        state=job_hash(job_json(found.job)),
        shown=params.job_hash,
        differences=differences,
        statement=save_lines(before, after, differences, sends_out=False),
    )


async def job_use_model(
    context: LinkContext, params: JobUseModelParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan giving the job another model, which its next run starts on.

    What a kept job has read goes to a model elsewhere only by your yes, given
    with the press.
    """
    found = await saved_job(context.own.get(JobsParts), params.job)
    if not isinstance(found, SavedJob):
        return found
    after = replace(found.job, model=params.model or None)
    if after == found.job:
        return Unchanged(JobUseModelReturns(at_pos=0))
    version = await version_now(version_stores(context))
    if isinstance(version, Failure):
        return version
    profiles = {entry.name: entry.profile for entry in entries_of(version.active)}
    out = await _goes_out(context, after)
    if isinstance(out, Failure):
        return out
    if out and params.send_out is not True:
        return refusal("goes_out", GOES_OUT)
    if out:
        after = sent_out(after, context.clock.now())
    problem = model_problem(after, profiles)
    if problem is not None:
        return refusal("bad_job", NOT_SO.format(problem))
    return Plan(
        _put(found.job, after, JobUseModelReturns(at_pos=0), client), state=params.job
    )


async def _goes_out(context: LinkContext, after: ScheduledJob) -> bool | Failure:
    # Whether what is kept here of the job would reach a model elsewhere.
    here = await starts_here(context, after.model)
    return here if isinstance(here, Failure) else needs_your_yes(after, here)


def _put(
    before: ScheduledJob, after: ScheduledJob, result: object, client: str
) -> Saved:
    return Saved(
        ActChange(put_job=JobPut(after, job_hash(job_json(before)), ByYou(client))),
        result,
        clash=refusal("changed_since_shown", CHANGED),
    )


ACTS: Mapping[str, ActRow] = {
    "job.use_model": ActRow(handler=job_use_model),
    "job.put_back": ActRow(handler=job_put_back),
}
