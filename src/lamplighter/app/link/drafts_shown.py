"""Jobs and their drafts as the link shows them.

A draft is shown beside the job it changes, so the owner sees what a save
would change and what it would take. A draft whose job is saved exactly as
drafted was left by a kill between the save and the step that takes the
draft away, and is not shown.
"""

import asyncio
from collections.abc import Sequence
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
from lamplighter.core.job_kept import sends_out
from lamplighter.core.link import job_draft_record, job_record
from lamplighter.ports import Failure, SavedFinding, SavedJob
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_wire import to_wire


def job_shown(
    folder: Path, saved: SavedJob, now: datetime, found: Sequence[SavedFinding] = ()
) -> records.Job:
    """Give a job as the link shows it, its first look's script read from the store.

    `found` is what a check found, the newest first.
    """
    return job_record(saved, wake_script(folder, saved.job.wake_test), now, found)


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


def is_saved(draft: StoredDraft, saved: Sequence[SavedJob]) -> bool:
    """Say whether the draft's job is saved exactly as drafted."""
    return any(each.job == draft.job for each in saved)


async def drafts_shown(
    folder: Path, checks: ChecksParts, saved: Sequence[SavedJob], now: datetime
) -> tuple[records.JobDraft, ...] | Failure:
    """Give every draft not yet saved, oldest first."""
    drafts = await asyncio.to_thread(read_drafts, folder)
    shown: list[records.JobDraft] = []
    for draft in drafts:
        if is_saved(draft, saved):
            continue
        record = await draft_shown(folder, checks, draft, (saved, now))
        if isinstance(record, Failure):
            return record
        shown.append(record)
    return tuple(shown)


async def draft_shown(
    folder: Path,
    checks: ChecksParts,
    draft: StoredDraft,
    saved_now: tuple[Sequence[SavedJob], datetime],
) -> records.JobDraft | Failure:
    """Give one draft, beside the saved job of its id, if there is one.

    The job it is compared with is the one saved now. When that is not
    the one the draft replaces, a save is refused, and the page shows why.
    """
    saved, now = saved_now
    check = await _drafted_check(folder, checks, draft)
    if isinstance(check, Failure):
        return check
    current = saved_as(saved, draft.job.id)
    before = None if current is None else job_shown(folder, current, now)
    # The draft's job stands where the job it changes does.
    standing = None if current is None else current.standing
    drafted = SavedJob(draft.job, draft.made_at, standing)
    shown_hash = draft_hash(draft, None if check is None else to_wire(check))
    return job_draft_record(
        (draft.draft_id, shown_hash, draft.made_at),
        (job_shown(folder, drafted, now), draft.replaces),
        before,
        check,
        current is not None and sends_out(current.job, draft.job),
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


def saved_as(saved: Sequence[SavedJob], job_id: str) -> SavedJob | None:
    """Give the saved job of this id, or None."""
    return next((each for each in saved if each.job.id == job_id), None)
