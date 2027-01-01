"""Whether a job is on, paused or ended at a moment. Pure.

A pause with a date and an end with a date are read against the clock, and
nothing is written when the date comes.
"""

from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from lamplighter.ports import ScheduledJob

type JobState = Literal["on", "paused", "ended"]


def job_state(job: ScheduledJob, now: datetime) -> JobState:
    """Say whether the job is on, paused or ended at `now`."""
    ends = ends_at(job)
    if job.ended_at is not None or (ends is not None and now >= ends):
        return "ended"
    if job.paused_at is None:
        return "on"
    goes_on = goes_on_at(job)
    return "paused" if goes_on is None or now < goes_on else "on"


def ends_at(job: ScheduledJob) -> datetime | None:
    """Give the moment the day of the job's `until` is over, or None with no day."""
    if job.until is None or job.until.date is None:
        return None
    return day_over(job.until.date, job.zone)


def day_over(day: str, zone: str) -> datetime:
    """Give the moment a day such as `2026-12-31` is over in the zone."""
    return _day_start(date.fromisoformat(day) + timedelta(days=1), zone)


def goes_on_at(job: ScheduledJob) -> datetime | None:
    """Give the moment a pause with a date is over, or None with no date."""
    if job.paused_until is None:
        return None
    return _day_start(date.fromisoformat(job.paused_until), job.zone)


def _day_start(day: date, zone: str) -> datetime:
    return datetime.combine(day, time(), ZoneInfo(zone)).astimezone(UTC)
