"""The times your jobs are still due, as the owner link gives them. Pure."""

from collections.abc import Sequence, Set
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from lamplighter.core.schedule import next_after, occurrences
from lamplighter.ports import ScheduledJob, utc_text
from lamplighter.ports import owner_records as records

# The step below a whole instant: `occurrences` takes the times after its
# start, and a day's own start must be in it.
_TICK = timedelta(microseconds=1)


def day_span(day: str, zone: ZoneInfo) -> tuple[datetime, datetime] | None:
    """Give the start of the day in `zone` and the start of the next, or None.

    None is for text that is not a day written 2026-12-09. A day that
    a clock change shortens or lengthens is that long.
    """
    try:
        found = date.fromisoformat(day)
    except ValueError:
        return None
    if found.isoformat() != day:
        # Python also reads 20261209; the link takes the one form.
        return None
    start = datetime.combine(found, time(), zone)
    end = datetime.combine(found + timedelta(days=1), time(), zone)
    return start, end


def due_times(
    jobs: Sequence[ScheduledJob],
    start: datetime,
    end: datetime,
    skipped: Set[tuple[str, str]],
) -> tuple[records.DueTime, ...]:
    """Give every time a job is due at or after `start` and before `end`.

    They come soonest first, then by job id. `skipped` holds the due times
    you asked to skip, as a job's id and the saved time: those are given
    too, marked, so you can see what you skipped. A job that is
    paused or over has none.
    """
    found: list[records.DueTime] = []
    for job in jobs:
        name = records.JobName(job=job.id, kept_here=job.kept_here, rehearsal=False)
        for instant in occurrences(job, start - _TICK, end - _TICK):
            at = utc_text(instant)
            mine = (job.id, at) in skipped
            found.append(records.DueTime(job=name, at=at, skipped=mine))
    found.sort(key=lambda due: (due.at, due.job.job))
    return tuple(found)


def next_times(
    jobs: Sequence[ScheduledJob], now: datetime, skipped: Set[tuple[str, str]]
) -> tuple[records.DueTime, ...]:
    """Give each job its next time after `now`, soonest first, then by job id.

    The next time is the one the job's own record calls next, so the two
    always agree, however far off it is: tomorrow, or next week for a
    weekly job. A time you asked to skip comes too, marked, followed by
    the first time after it that is not skipped. A job that is paused
    or over has none, and neither has one with no time left.
    """
    found: list[records.DueTime] = []
    for job in jobs:
        name = records.JobName(job=job.id, kept_here=job.kept_here, rehearsal=False)
        instant = next_after(job, now)
        # Each pass moves on to a later time, and only finitely many are
        # skipped, so this ends.
        while instant is not None and (job.id, utc_text(instant)) in skipped:
            found.append(records.DueTime(job=name, at=utc_text(instant), skipped=True))
            instant = next_after(job, instant)
        if instant is not None:
            found.append(records.DueTime(job=name, at=utc_text(instant), skipped=False))
    found.sort(key=lambda due: (due.at, due.job.job))
    return tuple(found)
