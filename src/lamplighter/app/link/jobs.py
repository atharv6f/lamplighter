"""The capability `jobs`: your jobs as the service holds them, and their mark.

The jobs in force are the ones the service runs: the jobs file, or its
last good copy while the file fails. The reader, with the service down,
gives the ones a start of the service would take.
"""

from collections.abc import Mapping
from pathlib import Path

from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.core import JobsReading
from lamplighter.core.link import job_record, jobs_mark, marked
from lamplighter.ports import Failure, JobsFile
from lamplighter.ports.owner_records import (
    CollectionName,
    Job,
    JobListParams,
    JobListReturns,
    MarkedText,
)


async def job_list(
    context: LinkContext, params: JobListParams
) -> JobListReturns | Failure:
    """Give the jobs in force in the file's order, and the problem of a failing file.

    No job is drafted through the link yet, so there are no drafts.
    """
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    return await _listed(context, context.own.get(JobsParts), at_pos)


async def _jobs_rev(context: LinkContext) -> str | Failure:
    parts = context.own.find(JobsParts)
    if parts is None:
        # A link with no jobs wired, a test's, holds no jobs.
        return jobs_mark((), None, ())
    answer = await _listed(context, parts, at_pos=0)
    if isinstance(answer, Failure):
        return answer
    return answer.rev


async def _listed(
    context: LinkContext, parts: JobsParts, at_pos: int
) -> JobListReturns | Failure:
    reading = parts.reading()
    jobs = _jobs_of(context, parts, reading.in_force)
    problem = _problem_of(reading)
    skips = await parts.ledger.skips()
    if isinstance(skips, Failure):
        return skips
    return JobListReturns(
        jobs=jobs,
        drafts=(),
        problem=problem,
        rev=jobs_mark(jobs, problem, skips),
        at_pos=at_pos,
    )


def _jobs_of(
    context: LinkContext, parts: JobsParts, in_force: JobsFile | None
) -> tuple[Job, ...]:
    if in_force is None:
        return ()
    now = context.clock.now()
    return tuple(
        job_record(job, in_force.zone, _script(parts.folder, job.wake_test), now)
        for job in in_force.jobs
    )


def _problem_of(reading: JobsReading) -> MarkedText | None:
    # The line names the file and what is wrong in it, in the harness's words.
    return None if reading.problem is None else marked(reading.problem, "harness")


def _script(folder: Path, name: str | None) -> str | None:
    # The text of a first look's script, or None when the job has none or
    # its file is gone or cannot be read: the job's run is refused then,
    # and the tick says why.
    if name is None:
        return None
    try:
        data = (folder / CHECKS_FOLDER / f"{name}.sh").read_bytes()
    except OSError:
        return None
    # A script is run, not read as words, so bytes that are not text are
    # shown as the replacement character rather than refused.
    return data.decode("utf-8", errors="replace")


READS: Mapping[str, ReadHandler] = {"job.list": job_list}

MARKS: Mapping[CollectionName, MarkOf] = {"jobs": _jobs_rev}
