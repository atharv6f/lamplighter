"""What turning a paused job back on would do, from the ledger, files and rollout.

The missed time that would run at once is the one the next tick would
claim for the job if it were on now, worked out by the tick's own plan,
so the answer and the tick never differ.
"""

import dataclasses

from lamplighter.app.check_hashes import check_hashes, file_bytes
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.core import run_is_open, tick
from lamplighter.core.link import LastRun, changed_since
from lamplighter.ports import (
    RUN_STARTED,
    Failure,
    JobsFile,
    RowsQuery,
    ScheduledJob,
    rollout_state,
)
from lamplighter.ports.owner_link import PAGE
from lamplighter.ports.owner_records import ResumeFacts


async def if_resumed(
    context: LinkContext, parts: JobsParts, in_force: JobsFile, job: ScheduledJob
) -> ResumeFacts | Failure:
    """Give what turning `job`, a job of `in_force`, back on now would do."""
    last = await _last_run(context, parts, job.id)
    if isinstance(last, Failure):
        return last
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return rows
    hashes = check_hashes(parts.folder, in_force, file_bytes)
    at_once = await _runs_at_once(context, parts, in_force, job, hashes)
    if isinstance(at_once, Failure):
        return at_once
    return ResumeFacts(
        paused_since=job.paused_at,
        runs_at_once=at_once,
        changed=changed_since(job, last, hashes, rollout_state(rows).active),
        never_ran=last is None,
    )


async def _last_run(
    context: LinkContext, parts: JobsParts, job_id: str
) -> LastRun | None | Failure:
    # The job's newest row whose session holds a run the job started, a
    # page of rows at a time: a row skipped, or one whose first look found
    # nothing new, holds none.
    older_than: tuple[str, str] | None = None
    while True:
        page = await parts.ledger.page(
            RowsQuery(job_id=job_id, older_than=older_than, limit=PAGE)
        )
        if isinstance(page, Failure):
            return page
        for row in page:
            if row.session_id is None:
                continue
            events = await context.log.read(row.session_id, 0)
            if isinstance(events, Failure):
                return events
            starts = [
                event.payload
                for event in events
                if event.type == RUN_STARTED and event.payload.get("trigger") == "job"
            ]
            if starts:
                config = starts[-1].get("portable_config_id")
                return LastRun(
                    check_hash=row.check_hash,
                    wake_hash=row.wake_hash,
                    config=config if isinstance(config, str) else None,
                )
        if len(page) < PAGE:
            return None
        older_than = (page[-1].due_at, page[-1].key)


async def _runs_at_once(
    context: LinkContext,
    parts: JobsParts,
    in_force: JobsFile,
    job: ScheduledJob,
    hashes: dict[str, str | None],
) -> str | None | Failure:
    ledger = parts.ledger
    horizons = await ledger.horizons()
    if isinstance(horizons, Failure):
        return horizons
    newest = await ledger.newest_due()
    if isinstance(newest, Failure):
        return newest
    skips = await ledger.skips()
    if isinstance(skips, Failure):
        return skips
    open_jobs = await _open(context, parts, job.id)
    if isinstance(open_jobs, Failure):
        return open_jobs
    on = dataclasses.replace(job, enabled=True, paused_at=None)
    plan = tick(
        dataclasses.replace(in_force, jobs=(on,)),
        horizons,
        newest,
        context.clock.now(),
        open_jobs,
        hashes,
        {(skip.job_id, skip.due_at) for skip in skips},
    )
    claimed = [row.due_at for row in plan.rows if row.state == "running"]
    return claimed[0] if claimed else None


async def _open(
    context: LinkContext, parts: JobsParts, job_id: str
) -> set[str] | Failure:
    # The job's id when a run of it has not ended, as the ticker reads it:
    # the tick then writes the job's due time as an overlap.
    unsettled = await parts.ledger.unsettled()
    if isinstance(unsettled, Failure):
        return unsettled
    for row in unsettled:
        if row.job_id != job_id:
            continue
        events = await context.log.read(row.session_id or "", 0)
        if isinstance(events, Failure):
            return events
        if run_is_open(events):
            return {job_id}
    return set()
