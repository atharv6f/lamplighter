"""The wire that gives the jobs' handlers their parts.

The jobs live in the jobs file and the run ledger, which the service and
the reader both have, so the jobs are wired in both. Only the wiring
imports this file: the job ticker it reads the file with imports the
link.
"""

from lamplighter.app.check_hashes import file_bytes
from lamplighter.app.job_ticker import run_limits, start_outcome
from lamplighter.app.jobs_file_lock import JOBS_FILE, LAST_GOOD_FILE
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.own_parts import WireSources
from lamplighter.core import JobsReading, next_reading


def wire_jobs(sources: WireSources) -> JobsParts:
    """Give the jobs' parts, from the stores and the jobs a tick would put in force."""
    folder = sources.folder
    service = sources.service
    limits = run_limits(sources.config)
    if service is not None:
        ticker = service.jobs

        def as_next_tick() -> JobsReading:
            # The jobs the next tick puts in force, from the ticker's and the
            # file's: an act's change to the file shows at once, as the act
            # said it was done, and not up to a tick later. Nothing is told
            # or saved here: the tick still does that.
            data = file_bytes(folder / JOBS_FILE)
            if isinstance(data, OSError):
                return ticker.reading
            return next_reading(ticker.reading, data, limits).reading

        return JobsParts(
            sources.stores.jobs, as_next_tick, folder, limits, sources.rollout
        )

    def on_disk() -> JobsReading:
        # The reader runs while the service is down, so it reads the jobs
        # a start of the service would put in force.
        data = file_bytes(folder / JOBS_FILE)
        last_good = file_bytes(folder / LAST_GOOD_FILE)
        return start_outcome(data, last_good, limits).reading

    return JobsParts(sources.stores.jobs, on_disk, folder, limits, sources.rollout)
