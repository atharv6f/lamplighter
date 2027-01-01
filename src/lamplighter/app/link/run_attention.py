"""The attention list's source of runs that failed, asked you, or end their job."""

from collections.abc import Sequence

from lamplighter.app.link.attention_sessions import counted_now
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.saved_jobs import set_up_jobs
from lamplighter.core.link import run_entries
from lamplighter.ports import Failure, ScheduledJob
from lamplighter.ports.owner_records import AttentionEntry


async def runs_to_look_at(context: LinkContext) -> tuple[AttentionEntry, ...] | Failure:
    """Give an entry for each session's newest run that failed or was not checked."""
    folds = await counted_now(context)
    if isinstance(folds, Failure):
        return folds
    jobs = await _jobs(context)
    if isinstance(jobs, Failure):
        return jobs
    return run_entries(folds, context.clock.now(), jobs)


async def _jobs(context: LinkContext) -> Sequence[ScheduledJob] | Failure:
    # A service with no jobs has no parts of theirs, and no run of one.
    parts = context.own.find(JobsParts)
    return () if parts is None else await set_up_jobs(parts.saved)
