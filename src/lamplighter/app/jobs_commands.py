"""The `jobs check` and `jobs list` commands: the jobs file as the service reads it."""

from datetime import datetime
from pathlib import Path
from typing import TextIO
from zoneinfo import ZoneInfo

from lamplighter.app.job_ticker import NOT_OFFERED
from lamplighter.app.jobs_file_lock import JOBS_FILE, LAST_GOOD_FILE
from lamplighter.core import counted, first_reading, next_after
from lamplighter.ports import (
    Failure,
    JobLedger,
    JobLimits,
    JobsFile,
    OccurrenceRow,
    ScheduledJob,
    read_jobs_file,
)

# The ledger's rows go back no further than this, so every row is after it.
_EVER = "2000-01-01T00:00:00.000Z"
_ROWS_SHOWN = 20
NO_FILE = "There is no jobs.toml, so no jobs are in force."


def jobs_check(
    folder: Path,
    limits: JobLimits,
    connector_rows: frozenset[str],
    out: TextIO,
    err: TextIO,
) -> int:
    """Print the file's first problem, or that it is valid. Exit 1 on a problem.

    The file is read as the service reads it: the same checks, in the same
    order, with the same run limits. Then each connector tool a job names
    must be one of `connector_rows`, the rows of the servers that passed
    their checks now, as a job's start asks again.
    """
    data = _bytes(folder / JOBS_FILE)
    if isinstance(data, OSError):
        print(f"jobs.toml could not be read: {data.strerror}.", file=err)
        return 1
    if data is None:
        print(NO_FILE, file=out)
        return 0
    found = read_jobs_file(data, limits)
    if isinstance(found, Failure):
        print(found.message, file=out)
        return 1
    for job in found.jobs:
        missing = [name for name in job.connector_tools if name not in connector_rows]
        if missing:
            names = ", ".join(missing)
            line = f"connector_tools names {names}, {NOT_OFFERED}"
            print(f'jobs.toml: job "{job.id}": {line}.', file=out)
            return 1
    print(f"jobs.toml is valid: {counted(len(found.jobs), 'job')}.", file=out)
    return 0


async def jobs_list(
    folder: Path,
    limits: JobLimits,
    ledger: JobLedger,
    now: datetime,
    out: TextIO,
    err: TextIO,
) -> int:
    """Print the jobs in force with each one's next time, then the ledger's last rows.

    The jobs in force are those a start of the service would take: the
    file, or its last good copy when the file fails. Times are in the
    file's zone.
    """
    data = _bytes(folder / JOBS_FILE)
    last_good = _bytes(folder / LAST_GOOD_FILE)
    if isinstance(data, OSError):
        print(f"jobs.toml could not be read: {data.strerror}.", file=err)
        return 1
    kept = None if isinstance(last_good, OSError) else last_good
    reading = first_reading(data, kept, limits).reading
    if reading.problem is not None:
        print(reading.problem, file=out)
        print("So the last good version is in force, if there is one.", file=out)
    rows = await ledger.rows(_EVER, _ROWS_SHOWN)
    if isinstance(rows, Failure):
        print(rows.message, file=err)
        return 1
    for line in (
        *_job_lines(reading.in_force, now),
        *_row_lines(reading.in_force, rows),
    ):
        print(line, file=out)
    return 0


def _job_lines(jobs: JobsFile | None, now: datetime) -> list[str]:
    if jobs is None or not jobs.jobs:
        return ["No jobs are in force."]
    zone = ZoneInfo(jobs.zone)
    lines = [f"Jobs in force, times in {jobs.zone}:"]
    for job in jobs.jobs:
        lines.append(f"  {_named(job)}: {_next(job, jobs.zone, zone, now)}")
    return lines


def _named(job: ScheduledJob) -> str:
    # At the Mac's own terminal a private job may be named.
    return f"{job.id} (private)" if job.private else job.id


def _next(job: ScheduledJob, name: str, zone: ZoneInfo, now: datetime) -> str:
    if not job.enabled:
        return "off"
    at = next_after(job, name, now)
    if at is None:
        return "no time left"
    return f"next {at.astimezone(zone):%Y-%m-%d %H:%M %a}"


def _row_lines(jobs: JobsFile | None, rows: tuple[OccurrenceRow, ...]) -> list[str]:
    if not rows:
        return ["The ledger has no rows yet."]
    # With no jobs in force there is no zone to show the times in.
    zone = ZoneInfo(jobs.zone) if jobs is not None else ZoneInfo("UTC")
    lines = [f"The last {counted(len(rows), 'row')} of the ledger, newest first:"]
    for row in rows:
        due = datetime.fromisoformat(row.due_at).astimezone(zone)
        why = f": {row.reason}" if row.reason else ""
        lines.append(f"  {due:%Y-%m-%d %H:%M} {row.job_id} {row.state}{why}")
    return lines


def _bytes(path: Path) -> bytes | None | OSError:
    # None for a missing file, which the service reads as no jobs.
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as error:
        return error
