"""Saving a job's draft into the jobs file, removing a job, and throwing a draft away.

A save writes exactly the draft you were shown: the jobs file must still
hold the job the draft replaces, or no job of its id for a new one, and
the draft's hash must be the one you saw. Its check moves into the checks
folder first, under a name no other script has, so a kill before the
file is written leaves only a check no job names. The file is written
whole, and the draft is kept: a draft whose job is in force as drafted is
saved, which no list shows, and the next save takes it away. So a repeat
after a kill finds the draft and the job in force exactly as drafted,
and is done. The other drafts of the job go with the save: each was made
against the job as it was, so none of them could be saved any more.
"""

import asyncio
import os
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from lamplighter.adapters import flush_folder, replace_flushed
from lamplighter.adapters.script_check import measured_path, script_path
from lamplighter.app.check_hashes import file_bytes
from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.app.job_drafts import (
    StoredDraft,
    draft_checks,
    read_draft,
    read_drafts,
    remove_draft,
)
from lamplighter.app.jobs_file_lock import JOBS_FILE, jobs_file_held, write_jobs_file
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.checks_parts import ChecksParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.drafts_shown import (
    draft_shown,
    in_force_job,
    is_saved,
    job_shown,
)
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.planted_cases import planted_folder
from lamplighter.core import (
    changed_keys,
    job_keys,
    with_job_added,
    with_job_keys,
    without_job,
)
from lamplighter.core.link import job_differences, save_lines
from lamplighter.ports import (
    CLAIMS,
    Failure,
    FailureEffect,
    JobsFile,
    OccurrenceRow,
    awaited_account,
    file_hash,
    job_hash,
    job_json,
    read_jobs_file,
    toml_string,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    Job,
    JobDiscardDraftParams,
    JobDiscardDraftReturns,
    JobDraft,
    JobRemoveParams,
    JobRemoveReturns,
    JobSaveParams,
    JobSaveReturns,
)

DRAFT_GONE = "The draft is not there any more. Look again."
NOT_READY = "The draft's check is not drafted and tried yet."
FILE_PROBLEM = (
    "jobs.toml has a problem, so no job can be saved until it is fixed."
    " The jobs page shows it."
)
FILE_PROBLEM_REMOVE = (
    "jobs.toml has a problem, so no job can be removed until it is fixed."
    " The jobs page shows it."
)
JOB_CHANGED = "The job changed since this was drafted. Draft it again."
ID_TAKEN = "A job of this id was set up since this was drafted. Draft it again."
ZONE_CHANGED = "The jobs' time zone changed since this was drafted. Draft it again."
NOT_WRITTEN = (
    "jobs.toml could not take the job as drafted without touching other"
    " lines, or within the run settings' limits now. Draft it again."
)
CHECK_TAKEN = "A check named {name} with other words is in the checks folder already."
JOB_RUNNING = "A run of this job is going on. Wait for it to end."
NOT_REMOVED = (
    "jobs.toml could not be changed without touching other lines. Remove the"
    " job by hand: take its table out of the file."
)
_SOURCE = "jobs.toml"


async def job_save(
    context: LinkContext, params: JobSaveParams, client: str
) -> Plan | Refusal | Failure:
    """Plan putting a draft in force, at the level its differences take.

    The draft must be the one you saw, and its check ready.
    """
    parts = context.own.get(JobsParts)
    checks = context.own.get(ChecksParts)
    draft = await asyncio.to_thread(read_draft, parts.folder, params.draft)
    if draft is None:
        return refusal("changed_since_shown", DRAFT_GONE)
    used = await parts.ledger.newest_due()
    if isinstance(used, Failure):
        return used
    found = await asyncio.to_thread(_file_now, parts, draft.zone)
    if not isinstance(found, tuple):
        return found
    in_force = found[1]
    # Refused before any yes is asked when the file no longer holds what
    # the draft was made against, unless it holds the draft's job already.
    if draft.job not in in_force.jobs:
        new = _new_text(parts, draft, found, frozenset(used))
        if isinstance(new, Refusal):
            return new
    now = context.clock.now()
    shown = await draft_shown(parts.folder, checks, draft, (in_force, now))
    if isinstance(shown, Failure):
        return shown
    before = in_force_job(parts.folder, in_force, draft.job.id, now)
    if not _check_is_ready(draft, shown, before):
        return refusal("check_not_ready", NOT_READY)
    differences = job_differences(before, shown.job)

    async def write() -> JobSaveReturns | Refusal | Failure:
        used_now = await parts.ledger.newest_due()
        if isinstance(used_now, Failure):
            return used_now
        return await asyncio.to_thread(_saved, parts, draft, frozenset(used_now), now)

    return Plan(
        Written(write),
        state=shown.draft_hash,
        shown=params.draft_hash,
        differences=differences,
        statement=save_lines(before, shown.job, differences),
    )


def _check_is_ready(draft: StoredDraft, shown: JobDraft, before: Job | None) -> bool:
    # A coding job is judged by its repository's tests. A change may keep the
    # check in force, and a job you want no check for, or no fair one was
    # drafted for, has the claims check. Any other draft has its own, which must
    # have been tried.
    if draft.job.code is not None:
        return True
    if draft.check is None:
        kept = before is not None and before.check == shown.job.check
        return kept or shown.job.check == CLAIMS
    return shown.strength is not None


def _saved(
    parts: JobsParts, draft: StoredDraft, used: frozenset[str], now: datetime
) -> JobSaveReturns | Refusal | Failure:
    try:
        with jobs_file_held(parts.folder):
            return _saved_held(parts, draft, used, now)
    except OSError as error:
        # The check may have moved, or the file been written, before the
        # drive refused.
        return _unavailable(error, "unknown")


def _saved_held(
    parts: JobsParts, draft: StoredDraft, used: frozenset[str], now: datetime
) -> JobSaveReturns | Refusal | Failure:
    found = _file_now(parts, draft.zone)
    if not isinstance(found, tuple):
        return found
    text, in_force = found
    _saved_taken_away(parts.folder, in_force, draft.draft_id)
    current = next((job for job in in_force.jobs if job.id == draft.job.id), None)
    if in_force.zone == draft.zone and current == draft.job:
        # A save a kill cut short wrote the file and left the draft. Its
        # check is moved again, as the file names it.
        new = None
    else:
        new = _new_text(parts, draft, (text, in_force), used)
        if isinstance(new, Refusal):
            return new
    if draft.check is not None:
        taken = _check_moved(parts.folder, draft, draft.check)
        if taken is not None:
            return taken
    if new is not None:
        write_jobs_file(parts.folder, new)
    _drafts_taken_away(parts.folder, draft.job.id, keep=draft.draft_id)
    return _returns(parts, draft, now)


def _saved_taken_away(folder: Path, in_force: JobsFile, keep: str) -> None:
    # Each draft an earlier save put in force. The one being saved stays,
    # as a repeat of its save reads it.
    for draft in read_drafts(folder):
        if draft.draft_id != keep and is_saved(draft, in_force):
            remove_draft(folder, draft.draft_id)


def _drafts_taken_away(folder: Path, job_id: str, keep: str | None) -> None:
    # The job's drafts are of a job that is no longer in force as they had it.
    for draft in read_drafts(folder):
        if draft.job.id == job_id and draft.draft_id != keep:
            remove_draft(folder, draft.draft_id)


def _new_text(
    parts: JobsParts,
    draft: StoredDraft,
    file: tuple[str, JobsFile],
    used: frozenset[str],
) -> str | Refusal:
    # The file's text with the draft's job in it, or why the file no
    # longer holds what the draft was made against.
    text, in_force = file
    if in_force.zone != draft.zone:
        return refusal("changed_since_shown", ZONE_CHANGED)
    job_id = draft.job.id
    current = next((job for job in in_force.jobs if job.id == job_id), None)
    if draft.replaces is None:
        # An id is never used again, so a new job never takes an old
        # one's rows in the ledger.
        if current is not None or job_id in used:
            return refusal("changed_since_shown", ID_TAKEN)
        new = with_job_added(text, in_force, draft.job, parts.limits)
    else:
        if current is None or job_hash(job_json(current, draft.zone)) != draft.replaces:
            return refusal("changed_since_shown", JOB_CHANGED)
        keys = changed_keys(
            job_keys(current, parts.limits), job_keys(draft.job, parts.limits)
        )
        new = with_job_keys(text, in_force, draft.job, keys, parts.limits)
    return refusal("bad_job", NOT_WRITTEN) if new is None else new


def _check_moved(folder: Path, draft: StoredDraft, name: str) -> Refusal | None:
    """Move the draft's check into the checks folder, or say its name is taken.

    The planted cases move, and the measured file and the script are
    copied, so the draft still shows the same check until it is taken
    away. Each part already there under the name is kept: the name holds
    the script's hash, so it is this check's, put there by a save a kill
    cut short.
    """
    source, checks = draft_checks(folder, draft.draft_id), folder / CHECKS_FOLDER
    checks.mkdir(mode=0o700, parents=True, exist_ok=True)
    planted_from, planted_to = (
        planted_folder(source, name),
        planted_folder(checks, name),
    )
    if planted_from.is_dir() and not os.path.lexists(planted_to):
        os.rename(planted_from, planted_to)
    measured_from, measured_to = (
        measured_path(source, name),
        measured_path(checks, name),
    )
    if measured_from.is_file() and not os.path.lexists(measured_to):
        replace_flushed(measured_to, measured_from.read_bytes())
    script_from, script_to = script_path(source, name), script_path(checks, name)
    try:
        os.link(script_from, script_to)
    except FileExistsError:
        if script_to.read_bytes() != script_from.read_bytes():
            return refusal("changed_since_shown", CHECK_TAKEN.format(name=name))
    flush_folder(checks)
    return None


def _returns(parts: JobsParts, draft: StoredDraft, now: datetime) -> JobSaveReturns:
    job = job_shown(parts.folder, draft.job, draft.zone, now)
    return JobSaveReturns(job=job, at_pos=0)


def _file_now(parts: JobsParts, zone: str) -> tuple[str, JobsFile] | Refusal | Failure:
    # The file's text and jobs as they are now. With no file, the text a
    # new one starts with, in the zone the draft was made in.
    data = file_bytes(parts.folder / JOBS_FILE)
    if isinstance(data, OSError):
        return _unavailable(data, "none")
    if data is None:
        start = f"v = 1\nzone = {toml_string(zone)}\n"
        return start, JobsFile(zone, (), file_hash(start.encode("utf-8")))
    in_force = read_jobs_file(data, parts.limits)
    if isinstance(in_force, Failure):
        # Its problem may name a private job, so it is not repeated here.
        return refusal("bad_job", FILE_PROBLEM)
    return data.decode("utf-8"), in_force


async def job_remove(
    context: LinkContext, params: JobRemoveParams, client: str
) -> Plan | Refusal | Failure:
    """Plan taking a job's table out of the jobs file.

    Its rows stay in the ledger, so its id is never used again. A run of
    it going on is refused, so a run never ends with its job gone. One that
    still waits to start is no such run, and with its job gone it never
    starts. A job
    not in the file is the end state: a repeat after a kill finds it so.
    """
    parts = context.own.get(JobsParts)

    async def write() -> JobRemoveReturns | Refusal | Failure:
        open_rows = await parts.ledger.unsettled()
        if isinstance(open_rows, Failure):
            return open_rows
        for row in (each for each in open_rows if each.job_id == params.job):
            begun = await _has_begun(context, row)
            if isinstance(begun, Failure):
                return begun
            if begun:
                return refusal("job_running", JOB_RUNNING)
        return await asyncio.to_thread(_removed, parts, params.job)

    return Plan(Written(write), state=params.job)


async def _has_begun(context: LinkContext, row: OccurrenceRow) -> bool | Failure:
    if awaited_account(row) is None or row.session_id is None:
        return True
    events = await context.log.read(row.session_id, 0)
    return events if isinstance(events, Failure) else bool(events)


def _removed(parts: JobsParts, job_id: str) -> JobRemoveReturns | Refusal | Failure:
    try:
        with jobs_file_held(parts.folder):
            return _removed_held(parts, job_id)
    except OSError as error:
        # The job may have been taken out before the drive refused.
        return _unavailable(error, "unknown")


def _removed_held(
    parts: JobsParts, job_id: str
) -> JobRemoveReturns | Refusal | Failure:
    data = file_bytes(parts.folder / JOBS_FILE)
    if isinstance(data, OSError):
        return _unavailable(data, "none")
    if data is None:
        return JobRemoveReturns(at_pos=0)
    in_force = read_jobs_file(data, parts.limits)
    if isinstance(in_force, Failure):
        return refusal("bad_job", FILE_PROBLEM_REMOVE)
    if job_id not in {job.id for job in in_force.jobs}:
        return JobRemoveReturns(at_pos=0)
    new = without_job(data.decode("utf-8"), in_force, job_id, parts.limits)
    if new is None:
        return refusal("bad_job", NOT_REMOVED)
    write_jobs_file(parts.folder, new)
    _drafts_taken_away(parts.folder, job_id, keep=None)
    return JobRemoveReturns(at_pos=0)


async def job_discard_draft(
    context: LinkContext, params: JobDiscardDraftParams, client: str
) -> Plan | Refusal | Failure:
    """Plan throwing a draft away. A draft not there is the end state."""
    parts = context.own.get(JobsParts)

    async def write() -> JobDiscardDraftReturns | Failure:
        try:
            await asyncio.to_thread(remove_draft, parts.folder, params.draft)
        except OSError as error:
            return _unavailable(error, "none")
        return JobDiscardDraftReturns(at_pos=0)

    return Plan(Written(write), state=params.draft)


def _unavailable(error: OSError, effect: FailureEffect) -> Failure:
    return Failure(
        kind="unavailable",
        effect=effect,
        message=f"jobs.toml or a draft could not be changed: {error.strerror}.",
        source=_SOURCE,
    )


ACTS: Mapping[str, ActRow] = {
    "job.save": ActRow(handler=job_save),
    "job.remove": ActRow(handler=job_remove),
    "job.discard_draft": ActRow(handler=job_discard_draft),
}
