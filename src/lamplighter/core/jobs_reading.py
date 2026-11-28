"""Which jobs are in force, from one read of the jobs file to the next.

A file that fails its check leaves the jobs in force as they were, and each
failing version is told once. Pure: the caller reads the bytes and writes
the copy of the last good version.
"""

from dataclasses import dataclass

from lamplighter.ports.failure import Failure
from lamplighter.ports.jobs_file import JobLimits, JobsFile, file_hash, read_jobs_file


@dataclass(frozen=True, slots=True)
class JobsReading:
    """The jobs in force, and the last problem found, after one read.

    `in_force` is None when no version has ever passed, which means no
    jobs. `problem` is the line of the newest failing version, kept while
    the file stays as it is. `failing_hash` is that version's hash.
    """

    in_force: JobsFile | None
    problem: str | None
    failing_hash: str | None


@dataclass(frozen=True, slots=True)
class ReadOutcome:
    """A reading, and what the caller does about it.

    `tell` is set the first time a failing version is seen, and
    `last_good` holds the bytes to save as the last good version, when this
    read put a new version in force.
    """

    reading: JobsReading
    tell: bool
    last_good: bytes | None


NO_JOBS = JobsReading(in_force=None, problem=None, failing_hash=None)


def next_reading(
    before: JobsReading, data: bytes | None, limits: JobLimits
) -> ReadOutcome:
    """Give the jobs in force after reading the file's bytes, None when it is missing.

    A missing file is a file with no jobs, and nothing is said or saved.
    The same bytes as the version in force, or as the failing version
    already told, change nothing.
    """
    if data is None:
        return ReadOutcome(NO_JOBS, tell=False, last_good=None)
    hashed = file_hash(data)
    in_force = before.in_force
    if in_force is not None and in_force.hash == hashed:
        return ReadOutcome(
            JobsReading(in_force, None, None), tell=False, last_good=None
        )
    if hashed == before.failing_hash:
        return ReadOutcome(before, tell=False, last_good=None)
    found = read_jobs_file(data, limits)
    if isinstance(found, Failure):
        failing = JobsReading(in_force, found.message, hashed)
        return ReadOutcome(failing, tell=True, last_good=None)
    return ReadOutcome(JobsReading(found, None, None), tell=False, last_good=data)


def first_reading(
    data: bytes | None, last_good: bytes | None, limits: JobLimits
) -> ReadOutcome:
    """Give the jobs in force at start: the file, or its last good copy when it fails.

    The problem of a failing file is told at start as at any read. The copy
    is never saved again from itself.
    """
    outcome = next_reading(NO_JOBS, data, limits)
    if outcome.reading.problem is None or last_good is None:
        return outcome
    kept = read_jobs_file(last_good, limits)
    if isinstance(kept, Failure):
        return outcome
    reading = JobsReading(kept, outcome.reading.problem, outcome.reading.failing_hash)
    return ReadOutcome(reading, tell=True, last_good=None)
