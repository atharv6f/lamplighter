"""The one page or sheet a job keeps up to date, and the sheet its rows are in.

A page's own text is its layout, and its rows are in a sheet. So a run that
writes only rows can't break what you arranged.
"""

from dataclasses import dataclass, replace

from lamplighter.core.page_rows import may_hold_rows, sheet_named
from lamplighter.ports import (
    ArtifactHead,
    ArtifactLibrary,
    Failure,
    JobPut,
    JobStore,
    ScheduledJob,
    may_know,
    run_asker,
)
from lamplighter.ports.job_fields import job_hash, job_json
from lamplighter.ports.thing_change import ChangedBy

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
    library: ArtifactLibrary, artifact_id: str, private: bool
) -> Kept | str | Failure:
    """Give what a job with this artifact keeps, or why it can't be kept.

    `private` says whether the job is. One you deleted, or that the job may not
    know of, is as one that was never made.
    """
    at = await library.get(artifact_id)
    if isinstance(at, Failure):
        return at
    if (
        at is None
        or at.head.deleted_at is not None
        or not may_know(run_asker(private), at.head.private)
    ):
        return NO_SUCH.format(id=artifact_id)
    if at.head.type == "sheet":
        return Kept(at.head, at.head)
    if at.head.type != "page":
        return NOT_THAT_TYPE.format(id=artifact_id, type=at.head.type)
    named = sheet_named(at.parts)
    sheet = None if named is None else await library.head(named)
    if isinstance(sheet, Failure):
        return sheet
    if sheet is None or not may_hold_rows(at.head, sheet):
        return NO_ROWS.format(id=artifact_id)
    return Kept(at.head, sheet)


async def keep_problem(
    library: ArtifactLibrary, artifact_id: str, private: bool
) -> str | Failure | None:
    """Say why a job can't keep the artifact up to date, or None when it can."""
    found = await kept_artifact(library, artifact_id, private)
    return None if isinstance(found, Kept) else found


async def keep_from_now(
    jobs: JobStore, job: ScheduledJob, artifact_id: str, by: ChangedBy, at: str
) -> bool | Failure:
    """Save that the job keeps the artifact, and say whether it was saved.

    Nothing is saved for a job you changed or took away meanwhile: what you
    decided stands.
    """
    put = JobPut(replace(job, keeps=artifact_id), job_hash(job_json(job)), by)
    saved = await jobs.put(put, at)
    if isinstance(saved, Failure):
        return False if saved.kind == "conflict" else saved
    return True
