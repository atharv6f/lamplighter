"""Pausing a job and turning it back on over the owner link, in the jobs file.

The file is the one place a job's state is kept, so a pause is written
there: `enabled = false`, and when it was paused. Turning it back on
takes both away. The ticker reads the file again at its next tick. Each
act is noted only after the write, so a repeat after a kill finds the
job as the act left it and gives the same end.
"""

import asyncio
import dataclasses
from collections.abc import Mapping

from lamplighter.app.check_hashes import file_bytes
from lamplighter.app.jobs_file_lock import JOBS_FILE, jobs_file_held, write_jobs_file
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.if_resumed import if_resumed
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.core import with_job_keys
from lamplighter.core.link import marked, resume_lines
from lamplighter.ports import (
    Failure,
    JobsFile,
    ScheduledJob,
    job_hash,
    job_json,
    read_jobs_file,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    JobPauseParams,
    JobPauseReturns,
    JobResumeParams,
    JobResumeReturns,
)

NO_SUCH_JOB = "No job in the jobs file has that id."
FILE_PROBLEM = (
    "jobs.toml has a problem, so no job can be changed until it is fixed."
    " The jobs page shows it."
)
NOT_CLEAN = (
    "jobs.toml could not be changed without touching other lines. Pause the job"
    " by hand: write enabled = false in its table."
)
NOT_CLEAN_ON = (
    "jobs.toml could not be changed without touching other lines. Turn the"
    " job back on by hand: take enabled = false out of its table."
)
CHANGED = "The job changed since you saw it. Look again."
_SOURCE = "jobs.toml"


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
    found = _file_job(parts, job_id)
    if not isinstance(found, tuple):
        return found
    text, in_force, job = found
    if not job.enabled:
        return JobPauseReturns(at_pos=0)
    paused = dataclasses.replace(job, enabled=False, paused_at=at)
    keys = {"enabled": "false", "paused_at": f'"{at}"'}
    new = with_job_keys(text, in_force, paused, keys, parts.limits)
    if new is None:
        return refusal("bad_job", NOT_CLEAN)
    write_jobs_file(parts.folder, new)
    return JobPauseReturns(at_pos=0)


async def job_resume(
    context: LinkContext, params: JobResumeParams, client: str
) -> Plan | Refusal | Failure:
    """Plan turning a paused job back on, which always takes the stronger yes.

    The challenge says what the job does, what changed around it since it
    last ran, and whether a missed time runs at once. It is made for the
    job as you saw it: a job changed since is refused. A job already on is
    left as it is.
    """
    parts = context.own.get(JobsParts)
    found = _file_job(parts, params.job)
    if not isinstance(found, tuple):
        return found
    _, in_force, job = found
    state = job_hash(job_json(job, in_force.zone))
    statement = (marked(f"{job.id} is on already. Nothing changes.", "harness"),)
    if job.enabled:
        # Nothing to say yes to, so no state can have moved under you.
        state = params.job_hash
    else:
        facts = await if_resumed(context, parts, in_force, job)
        if isinstance(facts, Failure):
            return facts
        statement = resume_lines(job, facts)

    async def write() -> JobResumeReturns | Refusal | Failure:
        return await asyncio.to_thread(_resumed, parts, params.job, params.job_hash)

    return Plan(
        Written(write),
        state=state,
        shown=params.job_hash,
        statement=statement,
        why="adds_power",
    )


def _file_job(
    parts: JobsParts, job_id: str
) -> tuple[str, JobsFile, ScheduledJob] | Refusal | Failure:
    # The file's text and jobs, and the job as the file holds it now,
    # which is what the act changes.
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
    return data.decode("utf-8"), in_force, job


def _resumed(
    parts: JobsParts, job_id: str, shown: str
) -> JobResumeReturns | Refusal | Failure:
    try:
        with jobs_file_held(parts.folder):
            return _resumed_held(parts, job_id, shown)
    except OSError as error:
        return _unavailable(error)


def _resumed_held(
    parts: JobsParts, job_id: str, shown: str
) -> JobResumeReturns | Refusal | Failure:
    found = _file_job(parts, job_id)
    if not isinstance(found, tuple):
        return found
    text, in_force, job = found
    if job.enabled:
        return JobResumeReturns(at_pos=0)
    if job_hash(job_json(job, in_force.zone)) != shown:
        # The file changed between the challenge and the lock.
        return refusal("changed_since_shown", CHANGED)
    on = dataclasses.replace(job, enabled=True, paused_at=None)
    keys: dict[str, str | None] = {"enabled": None, "paused_at": None}
    new = with_job_keys(text, in_force, on, keys, parts.limits)
    if new is None:
        return refusal("bad_job", NOT_CLEAN_ON)
    write_jobs_file(parts.folder, new)
    return JobResumeReturns(at_pos=0)


ACTS: Mapping[str, ActRow] = {
    "job.pause": ActRow(handler=job_pause),
    "job.resume": ActRow(handler=job_resume),
}
