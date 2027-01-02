"""Your jobs as they are set up now, without where each stands."""

from lamplighter.ports import Failure, JobStore, ScheduledJob


async def set_up_jobs(store: JobStore) -> tuple[ScheduledJob, ...] | Failure:
    """Give the setup of every job, the one set up first coming first."""
    saved = await store.all()
    if isinstance(saved, Failure):
        return saved
    return tuple(each.job for each in saved)


async def jobs_with_a_page(store: JobStore) -> tuple[ScheduledJob, ...] | Failure:
    """Give the setup of every job but your checks, which live each in a chat."""
    jobs = await set_up_jobs(store)
    if isinstance(jobs, Failure):
        return jobs
    return tuple(job for job in jobs if job.watch is None)
