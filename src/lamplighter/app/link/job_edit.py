"""Saving a job's draft, removing a job, and throwing a draft away.

A save writes exactly the draft you were shown: the saved job must still
be the one the draft replaces, or no job may have had the id of a new one,
and the draft's hash must be the one you saw. Its check moves into the checks
folder first, under a name no other script has, so a kill before the
job is saved leaves only a check no job names. The job is saved in one
transaction with the act. Then its drafts are taken away: each was made
against the job as it was, so none of them could be saved any more. A kill
before that leaves a draft whose job is saved as drafted, which no list
shows, and the next draft of any job takes it away.
"""

import asyncio
import logging
import os
from collections.abc import Mapping, Sequence
from pathlib import Path

from lamplighter.adapters import flush_folder, replace_flushed
from lamplighter.adapters.script_check import measured_path, script_path
from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.app.job_drafts import (
    StoredDraft,
    draft_checks,
    read_draft,
    read_drafts,
    remove_draft,
)
from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Unchanged, Written
from lamplighter.app.link.checks_parts import ChecksParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.drafts_shown import draft_shown, job_shown, saved_as
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.planted_cases import planted_folder
from lamplighter.core.job_settings import repo_problem
from lamplighter.core.link import job_differences, save_lines
from lamplighter.ports import (
    CLAIMS,
    ActChange,
    ByYou,
    Failure,
    FailureEffect,
    JobPut,
    JobRemoval,
    JsonObject,
    SavedJob,
    job_hash,
    job_json,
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
JOB_CHANGED = "The job changed since this was drafted. Draft it again."
ID_TAKEN = "A job of this id was set up since this was drafted. Draft it again."
NO_REPO = "The job can't be saved: {}."
CHECK_TAKEN = "A check named {name} with other words is in the checks folder already."
JOB_RUNNING = "A run of this job is going on. Wait for it to end."

_log = logging.getLogger(__name__)


async def job_save(
    context: LinkContext, params: JobSaveParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan saving a draft's job, at the level its differences take.

    The draft must be the one you saw, and its check ready. A job that is
    saved exactly as drafted already is left as it is.
    """
    parts = context.own.get(JobsParts)
    checks = context.own.get(ChecksParts)
    draft = await asyncio.to_thread(read_draft, parts.folder, params.draft)
    if draft is None:
        return refusal("changed_since_shown", DRAFT_GONE)
    saved = await parts.saved.all()
    if isinstance(saved, Failure):
        return saved
    now = context.clock.now()
    current = saved_as(saved, draft.job.id)
    standing = None if current is None else current.standing
    drafted = SavedJob(draft.job, draft.made_at, standing)
    result = JobSaveReturns(job=job_shown(parts.folder, drafted, now), at_pos=0)
    if current is not None and current.job == draft.job:
        return Unchanged(result)
    # Refused before any yes is asked when the job is no longer what the
    # draft was made against.
    unfit = await _unfit(parts, draft, current)
    if unfit is not None:
        return unfit
    shown = await draft_shown(parts.folder, checks, draft, (saved, now))
    if isinstance(shown, Failure):
        return shown
    before = None if current is None else job_shown(parts.folder, current, now)
    if not _check_is_ready(draft, shown, before):
        return refusal("check_not_ready", NOT_READY)
    differences = job_differences(before, shown.job)
    put = Saved(
        ActChange(put_job=JobPut(draft.job, draft.replaces, ByYou(client))),
        result,
        clash=_no_longer(draft),
    )
    return Plan(
        put if draft.check is None else _with_check(parts.folder, draft, put),
        state=shown.draft_hash,
        shown=params.draft_hash,
        differences=differences,
        statement=save_lines(before, shown.job, differences, shown.sends_out is True),
    )


async def _unfit(
    parts: JobsParts, draft: StoredDraft, current: SavedJob | None
) -> Refusal | Failure | None:
    # Why the draft can't be saved over the jobs as they are now, or None.
    # A repository the job codes in already is not asked about, as the draft
    # was not: the job can still be given a new time once it has gone.
    kept = current is not None and current.job.code == draft.job.code
    problem = None if kept else repo_problem(draft.job, parts.repos)
    if problem is not None:
        return refusal("bad_job", NO_REPO.format(problem))
    if draft.replaces is not None:
        same = current is not None and job_hash(job_json(current.job)) == draft.replaces
        return None if same else _no_longer(draft)
    used = await parts.saved.used_ids()
    if isinstance(used, Failure):
        return used
    return _no_longer(draft) if draft.job.id in used else None


def _no_longer(draft: StoredDraft) -> Refusal:
    # The refusal of a draft made against a job that is not there as it was.
    said = ID_TAKEN if draft.replaces is None else JOB_CHANGED
    return refusal("changed_since_shown", said)


def _check_is_ready(draft: StoredDraft, shown: JobDraft, before: Job | None) -> bool:
    # A coding job is judged by its repository's tests. A change may keep the
    # job's check, and a job you want no check for, or no fair one was
    # drafted for, has the claims check. Any other draft has its own, which must
    # have been tried.
    if draft.job.code is not None:
        return True
    if draft.check is None:
        kept = before is not None and before.check == shown.job.check
        return kept or shown.job.check == CLAIMS
    return shown.strength is not None


def _with_check(folder: Path, draft: StoredDraft, put: Saved) -> Written:
    # The save of a job whose check moves into the checks folder before it.
    async def write() -> Saved | Refusal | Failure:
        try:
            taken = await asyncio.to_thread(_check_moved, folder, draft)
        except OSError as error:
            # The check may have moved in part before the drive refused.
            return _unavailable(error, "unknown")
        return put if taken is None else taken

    return Written(write)


def _check_moved(folder: Path, draft: StoredDraft) -> Refusal | None:
    """Move the draft's check into the checks folder, or say its name is taken.

    The planted cases move, and the measured file and the script are
    copied, so the draft still shows the same check until it is taken
    away. Each part already there under the name is kept: the name holds
    the script's hash, so it is this check's, put there by a save a kill
    cut short.
    """
    name = draft.check or ""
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
    if saved_as(saved, params.job) is None:
        return Unchanged(result)
    removal = Saved(
        ActChange(remove_job=JobRemoval(params.job, ByYou(client))),
        result,
        clash=refusal("job_running", JOB_RUNNING),
    )
    return Plan(removal, state=params.job)


async def _saved_drafts_gone(
    context: LinkContext, params: JobSaveParams, answer: JsonObject
) -> JsonObject:
    job = answer.get("job")
    if isinstance(job, dict):
        await _drafts_gone(context, str(job.get("id")))
    return answer


async def _removed_drafts_gone(
    context: LinkContext, params: JobRemoveParams, answer: JsonObject
) -> JsonObject:
    await _drafts_gone(context, params.job)
    return answer


async def _drafts_gone(context: LinkContext, job_id: str) -> None:
    # The job is saved or removed whatever happens here, so a drive that
    # refuses is logged. A draft left behind can't be saved any more.
    folder = context.own.get(JobsParts).folder
    drafts: Sequence[StoredDraft] = await asyncio.to_thread(read_drafts, folder)
    for draft in drafts:
        if draft.job.id != job_id:
            continue
        try:
            await asyncio.to_thread(remove_draft, folder, draft.draft_id)
        except OSError as error:
            _log.warning(
                "The draft %s could not be removed: %s", draft.draft_id, error.strerror
            )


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
        message=f"A draft could not be changed: {error.strerror}.",
        source="job_drafts",
    )


ACTS: Mapping[str, ActRow] = {
    "job.save": ActRow(handler=job_save, after_save=_saved_drafts_gone),
    "job.remove": ActRow(handler=job_remove, after_save=_removed_drafts_gone),
    "job.discard_draft": ActRow(handler=job_discard_draft),
}
