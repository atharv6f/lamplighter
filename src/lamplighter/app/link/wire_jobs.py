"""The wire that gives the jobs' handlers their parts.

The jobs live in the jobs file and the run ledger, which the service and
the reader both have, so the jobs are wired in both. Only the wiring
imports this file: the job ticker it reads the file with imports the
link.
"""

from pathlib import Path

from lamplighter.app.job_ticker import (
    JOBS_FILE,
    LAST_GOOD_FILE,
    run_limits,
    start_outcome,
)
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.own_parts import WireSources
from lamplighter.core import JobsReading


def wire_jobs(sources: WireSources) -> JobsParts:
    """Give the jobs' parts, from the stores and the jobs the process holds."""
    folder = sources.folder
    service = sources.service
    if service is not None:
        ticker = service.jobs
        return JobsParts(sources.stores.jobs, lambda: ticker.reading, folder)
    limits = run_limits(sources.config)

    def on_disk() -> JobsReading:
        # The reader runs while the service is down, so it reads the jobs
        # a start of the service would put in force.
        data = _bytes(folder / JOBS_FILE)
        last_good = _bytes(folder / LAST_GOOD_FILE)
        return start_outcome(data, last_good, limits).reading

    return JobsParts(sources.stores.jobs, on_disk, folder)


def _bytes(path: Path) -> bytes | None | OSError:
    # None for a missing file, which the service reads as no jobs.
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as error:
        return error
