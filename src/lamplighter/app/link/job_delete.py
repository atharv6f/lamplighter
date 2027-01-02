"""Deleting a job, and the page it keeps up to date with it where you say so.

The job goes first, in one transaction with the act, and holds which page goes with
it. So a kill between the two can lose nothing: the page is still there, and a
repeat of the same act takes it away.
"""

from collections.abc import Mapping
from dataclasses import replace

from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Unchanged
from lamplighter.app.link.artifact_delete import being_sent
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.drafts_shown import saved_as
from lamplighter.app.link.job_edit import drafts_gone
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.ports import (
    ActChange,
    ByYou,
    Failure,
    JobRemoval,
    JsonObject,
    SavedJob,
    ThingName,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import JobRemoveParams, JobRemoveReturns

JOB_RUNNING = "A run of this job is going on. Wait for it to end."
ANOTHERS_PAGE = (
    "The job {} keeps the same page up to date. Delete this job by itself, and the"
    " page stays."
)


async def job_remove(
    context: LinkContext, params: JobRemoveParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan removing a job.

    Its runs stay in the ledger, so its id is never used again. A run of
    it going on is refused, so a run never ends with its job gone. One that
    still waits to start is no such run, and with its job gone it never
    starts. A job that is not there is removed already.
    """
    saved = await context.own.get(JobsParts).saved.all()
    if isinstance(saved, Failure):
        return saved
    result = JobRemoveReturns(at_pos=0)
    found = saved_as(saved, params.job)
    if found is None:
        return Unchanged(result)
    removal = JobRemoval(params.job, ByYou(client))
    page = found.job.keeps
    if params.with_page is True and page is not None:
        cannot = _anothers(saved, found) or await being_sent(
            context.own.get(KeptThings), page
        )
        if cannot is not None:
            return cannot
        removal = replace(removal, page=page)
    going_on = refusal("job_running", JOB_RUNNING)
    return Plan(
        Saved(ActChange(remove_job=removal), result, clash=going_on), state=params.job
    )


def _anothers(saved: tuple[SavedJob, ...], found: SavedJob) -> Refusal | None:
    for other in saved:
        if other.job.id != found.job.id and other.job.keeps == found.job.keeps:
            return refusal("bad_job", ANOTHERS_PAGE.format(other.job.name))
    return None


async def _the_rest_gone(
    context: LinkContext, params: JobRemoveParams, answer: JsonObject
) -> JsonObject:
    await drafts_gone(context, params.job)
    return await _page_gone(context, params, answer)


async def _page_gone(
    context: LinkContext, params: JobRemoveParams, answer: JsonObject
) -> JsonObject:
    # The deleted job says which page goes with it, so a repeat after a kill takes the
    # same one, and a job you brought back since keeps its page.
    if params.with_page is not True or "refusal" in answer:
        return answer
    kept, name = context.own.get(KeptThings), ThingName("job", params.job)
    stays: JsonObject = {**answer, "page_stays": True}
    gone = await kept.store.get(name)
    if isinstance(gone, Failure):
        return stays
    page = None if gone is None else gone.kept.get("page")
    if not isinstance(page, str):
        return answer
    changes = await context.own.get(JobsParts).changes.of(name)
    if isinstance(changes, Failure):
        return stays
    # The newest change is the delete, so the page's own list says the same of it.
    failed = await kept.artifacts.store.delete(page, changes[-1].by, "you")
    return answer if failed is None else stays


async def _page_gone_again(
    context: LinkContext, params: JobRemoveParams, answer: JsonObject
) -> JsonObject | Failure:
    # For a repeat of the act, whose saved answer has no place in the log yet.
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    return await _page_gone(context, params, {**answer, "at_pos": at_pos})


ACTS: Mapping[str, ActRow] = {
    "job.remove": ActRow(
        handler=job_remove, after_save=_the_rest_gone, on_repeat=_page_gone_again
    ),
}
