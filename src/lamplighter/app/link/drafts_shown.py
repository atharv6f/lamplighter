"""Jobs and their drafts as the link shows them, read from the store's files.

A draft is shown beside the job in force it changes, so the owner sees
what a save would change and what it would take. A draft whose job is in
force exactly as drafted was saved, by a save a kill cut short before it
took the draft away, and is not shown.
"""

import asyncio
from datetime import datetime
from pathlib import Path

from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.app.job_drafts import (
    StoredDraft,
    draft_checks,
    draft_hash,
    read_drafts,
)
from lamplighter.app.link.checks import check_in
from lamplighter.app.link.checks_parts import ChecksParts
from lamplighter.core.link import job_draft_record, job_record
from lamplighter.ports import Failure, JobsFile, ScheduledJob
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_wire import to_wire


def job_shown(folder: Path, job: ScheduledJob, zone: str, now: datetime) -> records.Job:
    """Give a job as the link shows it, its first look's script read from the store."""
    return job_record(job, zone, wake_script(folder, job.wake_test), now)


def wake_script(folder: Path, name: str | None) -> str | None:
    """Give the text of a first look's script, or None when there is none to show.

    None too when its file is gone or cannot be read: the job's run is
    refused then, and the tick says why.
    """
    if name is None:
        return None
    try:
        data = (folder / CHECKS_FOLDER / f"{name}.sh").read_bytes()
    except OSError:
        return None
    # A script is run, not read as words, so bytes that are not text are
    # shown as the replacement character rather than refused.
    return data.decode("utf-8", errors="replace")


def is_saved(draft: StoredDraft, in_force: JobsFile | None) -> bool:
    """Say whether the jobs in force hold the draft's job exactly as drafted."""
    if in_force is None or in_force.zone != draft.zone:
        return False
    return draft.job in in_force.jobs


async def drafts_shown(
    folder: Path, checks: ChecksParts, in_force: JobsFile | None, now: datetime
) -> tuple[records.JobDraft, ...] | Failure:
    """Give every draft not yet saved, oldest first."""
    drafts = await asyncio.to_thread(read_drafts, folder)
    shown: list[records.JobDraft] = []
    for draft in drafts:
        if is_saved(draft, in_force):
            continue
        record = await draft_shown(folder, checks, draft, (in_force, now))
        if isinstance(record, Failure):
            return record
        shown.append(record)
    return tuple(shown)


async def draft_shown(
    folder: Path,
    checks: ChecksParts,
    draft: StoredDraft,
    now_in_force: tuple[JobsFile | None, datetime],
) -> records.JobDraft | Failure:
    """Give one draft, beside the job in force of its id, if there is one.

    The job it is compared with is the one in force now. When that is not
    the one the draft replaces, a save is refused, and the page shows why.
    """
    in_force, now = now_in_force
    check = await _drafted_check(folder, checks, draft)
    if isinstance(check, Failure):
        return check
    before = in_force_job(folder, in_force, draft.job.id, now)
    shown_hash = draft_hash(draft, None if check is None else to_wire(check))
    return job_draft_record(
        (draft.draft_id, shown_hash, draft.made_at),
        (job_shown(folder, draft.job, draft.zone, now), draft.replaces),
        before,
        check,
    )


async def _drafted_check(
    folder: Path, checks: ChecksParts, draft: StoredDraft
) -> records.Check | None | Failure:
    # None for a draft whose check is not drafted yet, or whose file is
    # gone, which a save refuses as not ready.
    if draft.check is None:
        return None
    found = await check_in(
        draft_checks(folder, draft.draft_id), checks.ledger, draft.check, ()
    )
    return found if isinstance(found, (records.Check, Failure)) else None


def in_force_job(
    folder: Path, in_force: JobsFile | None, job_id: str, now: datetime
) -> records.Job | None:
    """Give the job of this id in force now as the link shows it, or None."""
    if in_force is None:
        return None
    job = next((one for one in in_force.jobs if one.id == job_id), None)
    return None if job is None else job_shown(folder, job, in_force.zone, now)
