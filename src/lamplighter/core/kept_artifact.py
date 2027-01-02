"""The one page or sheet a job keeps up to date, and the sheet its rows are in.

A page's own text is its layout, and its rows are in a sheet. So a run that
writes only rows can't break what you arranged.
"""

from dataclasses import dataclass, replace

from lamplighter.core.artifact_tabs import types_in
from lamplighter.core.page_rows import may_hold_rows, rows_in
from lamplighter.core.session_privacy import session_is_kept
from lamplighter.ports import (
    ArtifactHead,
    ArtifactLibrary,
    ArtifactVersion,
    ByLamplighter,
    ByRun,
    ByYou,
    EventLog,
    Failure,
    JobPut,
    JobStore,
    ScheduledJob,
    may_know,
    run_asker,
)
from lamplighter.ports.job_fields import job_hash, job_json

NO_SUCH = "No page or sheet has the id {id}."
NOT_THAT_TYPE = "A job keeps a page or a sheet up to date, and {id} is a {type}."
NO_ROWS = (
    "{id} is a page with no sheet, so there is nothing in it a run could keep up to"
    " date. Make it again over a sheet, or leave the page out."
)


@dataclass(frozen=True, slots=True)
class Kept:
    """What a job keeps up to date, and the sheet with its rows.

    The two are the same for a sheet kept by itself.
    """

    artifact: ArtifactHead
    sheet: ArtifactHead

    def holds(self, artifact_id: str) -> bool:
        """Say whether the artifact is the kept one, or has its rows."""
        return artifact_id in (self.artifact.artifact_id, self.sheet.artifact_id)


async def kept_artifact(
    library: ArtifactLibrary, artifact_id: str, kept_here: bool
) -> Kept | str | Failure:
    """Give what a job with this artifact keeps, or why it can't be kept.

    `kept_here` says whether the job is. One you deleted, or that the job may not
    know of, is as one that was never made.
    """
    at = await library.get(artifact_id)
    if isinstance(at, Failure):
        return at
    if (
        at is None
        or at.head.deleted_at is not None
        or not may_know(run_asker(kept_here), at.head.kept_here)
    ):
        return NO_SUCH.format(id=artifact_id)
    named = rows_in(at)
    if named == artifact_id:
        return Kept(at.head, at.head)
    if "page" not in types_in(at, None):
        return NOT_THAT_TYPE.format(id=artifact_id, type=at.head.type)
    sheet = None if named is None else await library.get(named)
    if isinstance(sheet, Failure):
        return sheet
    if sheet is None or not may_hold_rows(at.head, sheet):
        return NO_ROWS.format(id=artifact_id)
    return Kept(at.head, sheet.head)


async def kept_for_job(
    library: ArtifactLibrary, job: ScheduledJob, log: EventLog
) -> Kept | str | Failure:
    """Give what the job's own next run may keep up to date, or why it can't.

    Your yes to send a job out to a model elsewhere was for what it had read and
    written till then. What it keeps up to date is part of that, so the job goes
    on with it, until something else that stays on this Mac is written in it.
    """
    if job.keeps is None:
        raise ValueError("the job keeps nothing up to date")
    kept = await kept_artifact(library, job.keeps, kept_here=True)
    if job.kept_here or not isinstance(kept, Kept):
        return kept
    for head in (kept.artifact, kept.sheet):
        if not head.kept_here:
            continue
        opened = await _opened_by_your_yes(library, head, job, log)
        if isinstance(opened, Failure):
            return opened
        if not opened:
            return NO_SUCH.format(id=job.keeps)
    return kept


async def _opened_by_your_yes(
    library: ArtifactLibrary,
    head: ArtifactHead,
    job: ScheduledJob,
    log: EventLog,
) -> bool | Failure:
    if job.sent_out_at is None:
        return False
    versions = await library.versions(head.artifact_id)
    if isinstance(versions, Failure):
        return versions
    for version in versions:
        # The times are all written alike, so they compare as text.
        if version.at <= job.sent_out_at or isinstance(version.by, ByYou):
            continue
        if isinstance(version.by, ByLamplighter):
            known = await _looked_up_for_all(library, head.artifact_id)
        else:
            known = await _by_a_run_elsewhere(version, log)
        if isinstance(known, Failure) or not known:
            return known
    return True


async def _looked_up_for_all(
    library: ArtifactLibrary, artifact_id: str
) -> bool | Failure:
    """Say whether "Update now" wrote only what a run elsewhere could read itself."""
    look_ups = await library.look_ups(artifact_id)
    if isinstance(look_ups, Failure):
        return look_ups
    return not any(each.only_here for each in look_ups)


async def _by_a_run_elsewhere(
    version: ArtifactVersion, log: EventLog
) -> bool | Failure:
    """Say whether a run that wasn't kept on this Mac saved the version."""
    if not isinstance(version.by, ByRun):
        return False
    events = await log.read(version.by.session_id, 0)
    if isinstance(events, Failure):
        return events
    # A deleted chat has no event left to say whether it was kept.
    return bool(events) and not session_is_kept(events)


async def page_to_keep(
    library: ArtifactLibrary, artifact_id: str, kept_here: bool
) -> ArtifactHead | str | Failure:
    """Give the page or sheet that a job is to keep up to date, or why it can't."""
    found = await kept_artifact(library, artifact_id, kept_here)
    return found.artifact if isinstance(found, Kept) else found


async def keep_from_now(
    jobs: JobStore, job: ScheduledJob, artifact_id: str, at: str
) -> bool | Failure:
    """Save that the job keeps the artifact, and say whether it was saved.

    Nobody asked for it, so it is saved as Lamplighter's own doing, and is not the
    job's last change that you can undo. Nothing is saved for a job you changed or
    took away meanwhile: what you decided stands.
    """
    kept = replace(job, keeps=artifact_id)
    put = JobPut(kept, job_hash(job_json(job)), ByLamplighter())
    saved = await jobs.put(put, at)
    if isinstance(saved, Failure):
        return False if saved.kind == "conflict" else saved
    return True
