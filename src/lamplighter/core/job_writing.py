"""What a job's run may write: whose run it is, and the artifact its job keeps."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.job_run_before import JOB_TRIGGERS
from lamplighter.core.kept_artifact import (
    Kept,
    keep_from_now,
    kept_artifact,
    kept_for_job,
)
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    ArtifactLibrary,
    ByRun,
    Clock,
    Failure,
    JobStore,
    ScheduledJob,
    job_with_id,
    utc_text,
)


@dataclass(frozen=True, slots=True)
class JobWriting:
    """The job whose run writes, and what it keeps up to date, or None.

    `kept` is None too for one that was deleted, which is not made again.
    """

    job: ScheduledJob
    kept: Kept | None
    jobs: JobStore
    clock: Clock

    async def keep(
        self, library: ArtifactLibrary, artifact_id: str, by: ByRun
    ) -> bool | Failure:
        """Make a page of rows the job's own, when it has none yet.

        Says whether it did. A page with no rows of its own, such as a new
        report each week, is not one a job can keep up to date.
        """
        if self.job.keeps is not None:
            return False
        found = await kept_artifact(library, artifact_id, self.job.private)
        if isinstance(found, str | Failure):
            return found if isinstance(found, Failure) else False
        at = utc_text(self.clock.now())
        return await keep_from_now(self.jobs, self.job, artifact_id, by, at)


async def job_writing(
    session_id: str,
    trigger: str | None,
    spec: RunSpec,
    deps: Deps,
    every: Sequence[ScheduledJob],
) -> JobWriting | None | Failure:
    """Give the job whose own run this is, or None for any other run.

    What you ask for under a job's result is yours, so a run you started there
    changes whatever you ask it to. `every` is every job there is.
    """
    ledger, jobs, artifacts = deps.jobs, deps.saved_jobs, deps.artifacts
    if not spec.for_job or trigger not in JOB_TRIGGERS:
        return None
    if ledger is None or jobs is None or artifacts is None:
        return None
    row = await ledger.of_session(session_id)
    if row is None or isinstance(row, Failure):
        return row
    job = job_with_id(every, row.job_id)
    if job is None:
        return None
    kept = None
    if job.keeps is not None:
        kept = await kept_for_job(artifacts.library, job, deps.log)
        if isinstance(kept, Failure):
            return kept
    return JobWriting(job, None if isinstance(kept, str) else kept, jobs, deps.clock)
