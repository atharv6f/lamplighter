"""Pausing a job, ending it, keeping it going, and turning it back on, over the link.

Each changes the job's setup, saved in one transaction with the act. It
holds only for the job as it was read: one that a chat changed meanwhile
is refused, and nothing is written.
"""

from collections.abc import Mapping
from dataclasses import replace

from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Unchanged
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.if_resumed import if_resumed
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.saved_job import saved_job
from lamplighter.core.job_change import ended, paused_from, turned_on
from lamplighter.core.job_state import job_state
from lamplighter.core.link import Difference, resume_lines
from lamplighter.ports import (
    ActChange,
    ByYou,
    Failure,
    JobPut,
    SavedJob,
    ScheduledJob,
    is_date,
    job_hash,
    job_json,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    JobEndParams,
    JobEndReturns,
    JobKeepOnParams,
    JobKeepOnReturns,
    JobPauseParams,
    JobPauseReturns,
    JobResumeParams,
    JobResumeReturns,
    JobWatchAgainParams,
    JobWatchAgainReturns,
)

CHANGED = "The job changed since you saw it. Look again."
NOT_A_DAY = "The day it goes on again must be written YYYY-MM-DD, such as 2027-01-04."
NOT_A_CHECK = "This is a job, and turning one back on takes the stronger yes."
DAY_PASSED = "The day it goes on again must be after today."


async def job_pause(
    context: LinkContext, params: JobPauseParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan the pause of a job, up to the day it goes on again if one is given.

    A job that is paused already, or has ended, is left as it is. Its pause
    keeps its own day: a nearer one would turn the job on sooner, which
    takes more than a press.
    """
    if params.until is not None and not is_date(params.until):
        return refusal("bad_job", NOT_A_DAY)
    found = await saved_job(context.own.get(JobsParts), params.job)
    if not isinstance(found, SavedJob):
        return found
    now = context.clock.now()
    paused = paused_from(found.job, now, params.until)
    if paused == found.job:
        return Unchanged(JobPauseReturns(at_pos=0))
    if job_state(paused, now) != "paused":
        return refusal("bad_job", DAY_PASSED)
    return Plan(
        _put(found.job, paused, JobPauseReturns(at_pos=0), client), state=params.job
    )


async def job_end(
    context: LinkContext, params: JobEndParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan the end of a job, which keeps its runs and all it made.

    One that has ended is left as it is.
    """
    found = await saved_job(context.own.get(JobsParts), params.job)
    if not isinstance(found, SavedJob):
        return found
    over = ended(found.job, context.clock.now())
    if over == found.job:
        return Unchanged(JobEndReturns(at_pos=0))
    return Plan(
        _put(found.job, over, JobEndReturns(at_pos=0), client), state=params.job
    )


async def job_keep_on(
    context: LinkContext, params: JobKeepOnParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan keeping a job going after a run said that it is over.

    It names the words the run said hold. A job that ends by other words since is
    refused, as no run said those hold. One you kept going on the same words
    before is left as it is.
    """
    found = await saved_job(context.own.get(JobsParts), params.job)
    if not isinstance(found, SavedJob):
        return found
    words = None if found.job.until is None else found.job.until.words
    if words != params.words:
        return refusal("changed_since_shown", CHANGED)
    kept = replace(found.job, kept_on=words)
    if kept == found.job:
        return Unchanged(JobKeepOnReturns(at_pos=0))
    return Plan(
        _put(found.job, kept, JobKeepOnReturns(at_pos=0), client), state=params.job
    )


async def job_resume(
    context: LinkContext, params: JobResumeParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan turning a job back on, which takes the stronger yes when it sends by itself.

    The challenge says what the job does, what changed around it since it
    last ran, and whether a missed time runs at once. It is made for the
    job as you saw it: a job changed since is refused. A job already on is
    left as it is.
    """
    parts = context.own.get(JobsParts)
    found = await saved_job(parts, params.job)
    if not isinstance(found, SavedJob):
        return found
    job, now = found.job, context.clock.now()
    if job_state(job, now) == "on":
        return Unchanged(JobResumeReturns(at_pos=0))
    facts = await if_resumed(context, parts, job)
    if isinstance(facts, Failure):
        return facts
    on = turned_on(job, now)
    return Plan(
        _put(job, on, JobResumeReturns(at_pos=0), client),
        state=job_hash(job_json(job)),
        shown=params.job_hash,
        statement=resume_lines(job, on, facts),
        differences=(Difference("enabled", False, True), *_sends(job)),
    )


async def job_watch_again(
    context: LinkContext, params: JobWatchAgainParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan turning a check back on, with a press.

    A check only reads what is connected and tells you, so it gets no power by this
    that a stronger yes would have to guard. Any other job is refused.
    """
    found = await saved_job(context.own.get(JobsParts), params.job)
    if not isinstance(found, SavedJob):
        return found
    if found.job.watch is None:
        return refusal("bad_job", NOT_A_CHECK)
    on = turned_on(found.job, context.clock.now())
    if on == found.job:
        return Unchanged(JobWatchAgainReturns(at_pos=0))
    return Plan(
        _put(found.job, on, JobWatchAgainReturns(at_pos=0), client), state=params.job
    )


def _sends(job: ScheduledJob) -> tuple[Difference, ...]:
    # Off, it sent nowhere.
    places: list[JsonValue] = [line.tool for line in job.sends]
    return (Difference("sends", [], places),) if places else ()


def _put(
    before: ScheduledJob, after: ScheduledJob, result: object, client: str
) -> Saved:
    # The save of the job as it would be, if it is still as it was read.
    return Saved(
        ActChange(put_job=JobPut(after, job_hash(job_json(before)), ByYou(client))),
        result,
        clash=refusal("changed_since_shown", CHANGED),
    )


ACTS: Mapping[str, ActRow] = {
    "job.pause": ActRow(handler=job_pause),
    "job.end": ActRow(handler=job_end),
    "job.keep_on": ActRow(handler=job_keep_on),
    "job.resume": ActRow(handler=job_resume),
    "job.watch_again": ActRow(handler=job_watch_again),
}
