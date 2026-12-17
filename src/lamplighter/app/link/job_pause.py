"""Pausing a job over the owner link: a change to the jobs file, under its lock.

The file is the one place a job's state is kept, so a pause is written
there: `enabled = false`, and when it was paused. The ticker reads the
file again at its next tick, and from then on writes no row for the job.
The act is noted only after the write, so a repeat after a kill finds the
job paused and gives the same end.
"""

import asyncio
import dataclasses
from collections.abc import Mapping

from lamplighter.app.check_hashes import file_bytes
from lamplighter.app.jobs_file_lock import JOBS_FILE, jobs_file_held, write_jobs_file
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.core import with_job_keys
from lamplighter.ports import Failure, read_jobs_file, utc_text
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import JobPauseParams, JobPauseReturns

NO_SUCH_JOB = "No job in the jobs file has that id."
FILE_PROBLEM = (
    "jobs.toml has a problem, so no job can be changed until it is fixed."
    " The jobs page shows it."
)
NOT_CLEAN = (
    "jobs.toml could not be changed without touching other lines. Pause the job"
    " by hand: write enabled = false in its table."
)
_SOURCE = "job.pause"


async def job_pause(
    context: LinkContext, params: JobPauseParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the pause of a job: its table in the jobs file says it is off.

    A job already paused is left as it is, and the act still ends well, so
    a repeat after a kill ends the same way.
    """
    parts = context.own.get(JobsParts)
    at = utc_text(context.clock.now())

    async def write() -> JobPauseReturns | Refusal | Failure:
        # The lock's wait and the write are a few small file calls, made
        # off the loop so the link keeps answering.
        return await asyncio.to_thread(_paused, parts, params.job, at)

    return Plan(Written(write), state=params.job)


def _paused(
    parts: JobsParts, job_id: str, at: str
) -> JobPauseReturns | Refusal | Failure:
    try:
        with jobs_file_held(parts.folder):
            return _paused_held(parts, job_id, at)
    except OSError as error:
        return _unavailable(error)


def _unavailable(error: OSError) -> Failure:
    return Failure(
        kind="unavailable",
        effect="none",
        message=f"jobs.toml could not be changed: {error.strerror}.",
        source=_SOURCE,
    )


def _paused_held(
    parts: JobsParts, job_id: str, at: str
) -> JobPauseReturns | Refusal | Failure:
    data = file_bytes(parts.folder / JOBS_FILE)
    if isinstance(data, OSError):
        return _unavailable(data)
    if data is None:
        return refusal("no_such", NO_SUCH_JOB)
    in_force = read_jobs_file(data, parts.limits)
    if isinstance(in_force, Failure):
        # Its problem may name a private job, so it is not repeated here.
        return refusal("bad_job", FILE_PROBLEM)
    job = next((one for one in in_force.jobs if one.id == job_id), None)
    if job is None:
        return refusal("no_such", NO_SUCH_JOB)
    if not job.enabled:
        return JobPauseReturns(at_pos=0)
    paused = dataclasses.replace(job, enabled=False, paused_at=at)
    keys = {"enabled": "false", "paused_at": f'"{at}"'}
    text = with_job_keys(data.decode("utf-8"), in_force, paused, keys, parts.limits)
    if text is None:
        return refusal("bad_job", NOT_CLEAN)
    write_jobs_file(parts.folder, text)
    return JobPauseReturns(at_pos=0)


ACTS: Mapping[str, ActRow] = {"job.pause": ActRow(handler=job_pause)}
