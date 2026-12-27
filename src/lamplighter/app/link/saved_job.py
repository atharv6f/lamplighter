"""Finding one of your jobs for a call of the owner link."""

from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.ports import Failure, SavedJob
from lamplighter.ports.owner_link import Refusal, refusal

NO_SUCH_JOB = "No job has that id."


async def saved_job(parts: JobsParts, job_id: str) -> SavedJob | Refusal | Failure:
    """Give the job of this id as it is saved now, or `no_such`."""
    saved = await parts.saved.all()
    if isinstance(saved, Failure):
        return saved
    found = next((each for each in saved if each.job.id == job_id), None)
    return refusal("no_such", NO_SUCH_JOB) if found is None else found
