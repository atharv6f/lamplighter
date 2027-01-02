"""Putting a job back as it was before its last change, and giving it another model.

Each is one press on the job's page or in its chat, and saves the job in one
transaction with the act. It holds only for the job as it was read: one that a
chat changed meanwhile is refused, and nothing is written.
"""

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime

from lamplighter.app.chosen_routes import on_this_mac
from lamplighter.app.draft_in_use import version_now
from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Unchanged
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.deleted_skill import skills_in_use
from lamplighter.app.link.drafts_shown import job_shown
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.kept_here import starts_here
from lamplighter.app.link.models import ModelsParts, entries_of
from lamplighter.app.link.saved_job import job_with_a_page
from lamplighter.app.link.skill_reach import why_not_chosen
from lamplighter.core.job_change import never_runs
from lamplighter.core.job_kept import needs_your_yes, sent_out
from lamplighter.core.job_put_back import as_it_was, last_change
from lamplighter.core.job_settings import model_problem, repo_problem
from lamplighter.core.job_state import job_state
from lamplighter.core.kept_artifact import kept_for_job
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
NO_KEY = "There is no API key for that model. Add one first."
NO_PAGE = (
    "The page or sheet it kept up to date can't be kept any more. If you deleted it,"
    " bring that back first."
)
NO_SKILL = "No skill named {} is in use."
TIME_PASSED = "It was to run at a time that has passed, so it would never run."
DAY_PASSED = "Its last day then has passed, so it would be over at once."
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
    found = await job_with_a_page(parts, params.job)
    if not isinstance(found, SavedJob):
        return found
    changes = await parts.changes.of(ThingName("job", params.job))
    if isinstance(changes, Failure):
        return changes
    last = last_change(changes, found.job.zone)
    if last is None:
        return refusal("no_such", NEVER_CHANGED)
    was = as_it_was(found.job, last)
    if isinstance(was, str):
        return refusal("bad_job", NOT_SO.format(was))
    out = await _goes_out(context, was)
    if out:
        return out if isinstance(out, Failure) else refusal("goes_out", BACK_GOES_OUT)
    now = context.clock.now()
    cannot = _time_problem(found.job, was, now)
    if cannot is None:
        cannot = await _gone(context, found.job, was)
    if cannot is not None:
        return cannot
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
    found = await job_with_a_page(context.own.get(JobsParts), params.job)
    if not isinstance(found, SavedJob):
        return found
    after = replace(found.job, model=params.model or None)
    if after == found.job:
        return Unchanged(JobUseModelReturns(at_pos=0))
    out = await _goes_out(context, after)
    if isinstance(out, Failure):
        return out
    if out and params.send_out is not True:
        return refusal("goes_out", GOES_OUT)
    if out:
        after = sent_out(after, context.clock.now())
    cannot = await why_not_chosen(context, after)
    if cannot is None:
        cannot = await _model_refused(context, after)
    if cannot is not None:
        return cannot
    return Plan(
        _put(found.job, after, JobUseModelReturns(at_pos=0), client), state=params.job
    )


def _time_problem(
    before: ScheduledJob, after: ScheduledJob, now: datetime
) -> Refusal | None:
    # Why the job would never run again with the times it had.
    if job_state(after, now) == "ended" and job_state(before, now) != "ended":
        return refusal("bad_job", DAY_PASSED)
    if after.starts != before.starts and never_runs(after, now):
        return refusal("bad_job", TIME_PASSED)
    return None


async def _gone(
    context: LinkContext, before: ScheduledJob, after: ScheduledJob
) -> Refusal | Failure | None:
    # Why the job can't have what it had: it is in your settings no more, and every
    # run would be refused. What the job has now is not judged.
    if after.code != before.code:
        problem = repo_problem(after, context.own.get(JobsParts).repos)
        if problem is not None:
            return refusal("bad_job", NOT_SO.format(problem))
    if after.skill is not None and after.skill != before.skill:
        gone = await _skill_gone(context, after, after.skill)
        if gone is not None:
            return gone
    if after.keeps is not None and after.keeps != before.keeps:
        library = context.own.get(ArtifactParts).library
        kept = await kept_for_job(library, after, context.log)
        if isinstance(kept, Failure):
            return kept
        if isinstance(kept, str):
            return refusal("bad_job", NO_PAGE)
    if after.model != before.model:
        return await _model_refused(context, after)
    return None


async def _skill_gone(
    context: LinkContext, after: ScheduledJob, skill: str
) -> Refusal | Failure | None:
    skills = await skills_in_use(context)
    if isinstance(skills, Failure):
        return skills
    if skill not in skills:
        return refusal("bad_job", NO_SKILL.format(skill))
    return await why_not_chosen(context, after)


async def _model_refused(
    context: LinkContext, job: ScheduledJob
) -> Refusal | Failure | None:
    # Why the job's next run could not start on its model. One with no key is passed
    # over by a run, and you would be told of a model that never answers.
    version = await version_now(version_stores(context))
    if isinstance(version, Failure):
        return version
    entries = {entry.name: entry for entry in entries_of(version.active)}
    profiles = {name: entry.profile for name, entry in entries.items()}
    problem = model_problem(job, profiles)
    if problem is not None:
        return refusal("bad_job", NOT_SO.format(problem))
    entry = None if job.model is None else entries[job.model]
    if entry is None or on_this_mac(entry):
        return None
    has_key = context.own.get(ModelsParts).has_key
    return None if has_key(entry.profile.adapter) else refusal("no_key", NO_KEY)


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
