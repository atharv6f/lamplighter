"""The `jobs list` command: your jobs, and how the last runs went."""

from datetime import datetime
from typing import TextIO
from zoneinfo import ZoneInfo

from lamplighter.app.saved_jobs import set_up_jobs
from lamplighter.core import counted, next_after
from lamplighter.core.job_state import job_state
from lamplighter.core.mail_starts import starts_by_mail
from lamplighter.ports import (
    Failure,
    JobLedger,
    JobStore,
    OccurrenceRow,
    ScheduledJob,
)

# The ledger's rows go back no further than this, so every row is after it.
_EVER = "2000-01-01T00:00:00.000Z"
_ROWS_SHOWN = 20


async def jobs_list(
    saved: JobStore, ledger: JobLedger, now: datetime, out: TextIO, err: TextIO
) -> int:
    """Print each job with its next time, then the ledger's last rows.

    Each time is in its job's own zone. A row of a job that was removed has
    no zone any more, so its time is in UTC and says so.
    """
    jobs = await set_up_jobs(saved)
    if isinstance(jobs, Failure):
        print(jobs.message, file=err)
        return 1
    rows = await ledger.rows(_EVER, _ROWS_SHOWN)
    if isinstance(rows, Failure):
        print(rows.message, file=err)
        return 1
    for line in (*_job_lines(jobs, now), *_row_lines(jobs, rows)):
        print(line, file=out)
    return 0


def _job_lines(jobs: tuple[ScheduledJob, ...], now: datetime) -> list[str]:
    if not jobs:
        return ["No jobs are set up."]
    lines = ["Jobs, each in its own time zone:"]
    lines.extend(f"  {_named(job)}: {_next(job, now)}" for job in jobs)
    return lines


def _named(job: ScheduledJob) -> str:
    # At the Mac's own terminal a kept job may be named.
    marks = f"{job.zone}, kept on this Mac" if job.kept_here else job.zone
    return f"{job.id} ({marks})"


def _next(job: ScheduledJob, now: datetime) -> str:
    state = job_state(job, now)
    if state != "on":
        return state
    at = next_after(job, now)
    if at is None:
        return "waits for new email" if starts_by_mail(job) else "no time left"
    return f"next {at.astimezone(ZoneInfo(job.zone)):%Y-%m-%d %H:%M %a}"


def _row_lines(
    jobs: tuple[ScheduledJob, ...], rows: tuple[OccurrenceRow, ...]
) -> list[str]:
    if not rows:
        return ["The ledger has no rows yet."]
    zones = {job.id: job.zone for job in jobs}
    lines = [f"The last {counted(len(rows), 'row')} of the ledger, newest first:"]
    for row in rows:
        zone = zones.get(row.job_id, "UTC")
        due = datetime.fromisoformat(row.due_at).astimezone(ZoneInfo(zone))
        utc = "" if row.job_id in zones else " UTC"
        why = f": {row.reason}" if row.reason else ""
        lines.append(f"  {due:%Y-%m-%d %H:%M}{utc} {row.job_id} {row.state}{why}")
    return lines
