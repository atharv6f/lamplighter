"""Finding one of your jobs for a call of the owner link."""

from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.ports import Failure, SavedJob
from lamplighter.ports.owner_link import Refusal, refusal

NO_SUCH_JOB = "No job has that id."
A_CHECK = "That is a check. It is changed in its chat, and looks by itself."


async def saved_job(parts: JobsParts, job_id: str) -> SavedJob | Refusal | Failure:
    """Give the job of this id as it is saved now, or `no_such`."""
    saved = await parts.saved.all()
    if isinstance(saved, Failure):
        return saved
    found = next((each for each in saved if each.job.id == job_id), None)
    return refusal("no_such", NO_SUCH_JOB) if found is None else found


async def job_with_a_page(
    parts: JobsParts, job_id: str
) -> SavedJob | Refusal | Failure:
    """Give the job of this id as `saved_job` does, and refuse a check.

    A check has no page, no form and no run to start by hand.
    """
    found = await saved_job(parts, job_id)
    if isinstance(found, SavedJob) and found.job.watch is not None:
        return refusal("no_such", A_CHECK)
    return found
