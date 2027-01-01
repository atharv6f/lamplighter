"""The capability `jobs`: your jobs as they are saved, and their mark."""

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta

from lamplighter.app.link.all_artifacts import made_in
from lamplighter.app.link.artifacts import ArtifactParts, artifact_shown
from lamplighter.app.link.checks_parts import ChecksParts
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.drafts_shown import drafts_shown, job_shown
from lamplighter.app.link.if_resumed import if_resumed
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.saved_job import saved_job
from lamplighter.core.job_put_back import last_change, what_changed
from lamplighter.core.job_state import job_state
from lamplighter.core.link import due_times, jobs_mark
from lamplighter.ports import (
    ByRun,
    Failure,
    SavedFinding,
    SavedJob,
    ScheduledJob,
    ThingChange,
    ThingName,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ArtifactJob,
    CollectionName,
    Job,
    JobDraft,
    JobGetParams,
    JobGetReturns,
    JobLastChange,
    JobListParams,
    JobListReturns,
    ListedArtifact,
)

# The next few due times a job shows: as many as a glance takes in, from
# the coming month, so a job due once a year shows none rather than
# making the read walk its whole schedule.
_UPCOMING = 5
_UPCOMING_WITHIN = timedelta(days=31)
# How many of a check's newest findings are read. Some of them may still wait for
# their time, and those are not shown.
_FOUND_READ = 20


async def job_list(
    context: LinkContext, params: JobListParams
) -> JobListReturns | Failure:
    """Give every job, the oldest first, and the drafts not yet saved."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    return await _listed(context, context.own.get(JobsParts), at_pos)


async def _jobs_rev(context: LinkContext) -> str | Failure:
    parts = context.own.find(JobsParts)
    if parts is None:
        # A link with no jobs wired, a test's, holds no jobs.
        return jobs_mark((), (), ())
    answer = await _listed(context, parts, at_pos=0)
    if isinstance(answer, Failure):
        return answer
    return answer.rev


async def _listed(
    context: LinkContext, parts: JobsParts, at_pos: int
) -> JobListReturns | Failure:
    saved = await parts.saved.all()
    if isinstance(saved, Failure):
        return saved
    now = context.clock.now()
    jobs: list[Job] = []
    for each in saved:
        shown = await _shown(parts, each, now)
        if isinstance(shown, Failure):
            return shown
        jobs.append(shown)
    skips = await parts.ledger.skips()
    if isinstance(skips, Failure):
        return skips
    drafts = await _drafts_of(context, parts, saved)
    if isinstance(drafts, Failure):
        return drafts
    return JobListReturns(
        jobs=tuple(jobs),
        drafts=drafts,
        rev=jobs_mark(jobs, drafts, skips),
        at_pos=at_pos,
    )


async def _shown(parts: JobsParts, saved: SavedJob, now: datetime) -> Job | Failure:
    found: tuple[SavedFinding, ...] | Failure = ()
    if saved.job.watch is not None:
        found = await parts.findings.of_job(saved.job.id, _FOUND_READ)
        if isinstance(found, Failure):
            return found
    return job_shown(parts.folder, saved, now, found)


async def _drafts_of(
    context: LinkContext, parts: JobsParts, saved: Sequence[SavedJob]
) -> tuple[JobDraft, ...] | Failure:
    checks = context.own.find(ChecksParts)
    if checks is None:
        # A link with no bench book wired, a test's, shows no drafts: a
        # draft's check is shown with what its try caught, kept in the book.
        return ()
    return await drafts_shown(parts.folder, checks, saved, context.clock.now())


async def job_get(
    context: LinkContext, params: JobGetParams
) -> JobGetReturns | Refusal | Failure:
    """Give one job and its next few due times.

    A job that is paused or over comes with what turning it back on would do.
    """
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    parts = context.own.get(JobsParts)
    found = await saved_job(parts, params.job)
    if not isinstance(found, SavedJob):
        return found
    job = found.job
    skips = await parts.ledger.skips()
    if isinstance(skips, Failure):
        return skips
    now = context.clock.now()
    skipped = {(skip.job_id, skip.due_at) for skip in skips}
    upcoming = due_times((job,), now, now + _UPCOMING_WITHIN, skipped)
    resumed = None
    if job_state(job, now) != "on":
        resumed = await if_resumed(context, parts, job)
        if isinstance(resumed, Failure):
            return resumed
    shown = await _shown(parts, found, now)
    if isinstance(shown, Failure):
        return shown
    kept = await _kept_by(context, job)
    if isinstance(kept, Failure):
        return kept
    changes = await parts.changes.of(ThingName("job", job.id))
    if isinstance(changes, Failure):
        return changes
    return JobGetReturns(
        job=shown,
        upcoming=upcoming[:_UPCOMING],
        if_resumed=resumed,
        kept=kept,
        last_change=_last_change(changes, job.zone),
        at_pos=at_pos,
    )


async def _kept_by(
    context: LinkContext, job: ScheduledJob
) -> ListedArtifact | None | Failure:
    """Give the page or sheet the job keeps, or None once you deleted it."""
    if job.keeps is None:
        return None
    head = await context.own.get(ArtifactParts).library.head(job.keeps)
    if isinstance(head, Failure):
        return head
    if head is None or head.deleted_at is not None:
        return None
    chat = await made_in(context, head.artifact_id)
    if isinstance(chat, Failure):
        return chat
    return ListedArtifact(
        artifact=artifact_shown(head),
        changed_at=head.changed_at,
        session=chat,
        job=ArtifactJob(id=job.id, name=job.name, keeps=True),
        line=None,
    )


def _last_change(changes: Sequence[ThingChange], zone: str) -> JobLastChange | None:
    last = last_change(changes, zone)
    if last is None:
        return None
    run = last.by.run_id if isinstance(last.by, ByRun) else None
    return JobLastChange(at=last.at, changed=what_changed(last, zone), run=run)


READS: Mapping[str, ReadHandler] = {"job.list": job_list, "job.get": job_get}

MARKS: Mapping[CollectionName, MarkOf] = {"jobs": _jobs_rev}
