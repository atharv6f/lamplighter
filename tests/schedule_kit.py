"""Made-up jobs for the tests of the schedule, the tick and the run ledger."""

import dataclasses
from datetime import UTC, datetime

from lamplighter.ports import (
    WEEKDAYS,
    AtTimes,
    Every,
    Once,
    ScheduledJob,
    Start,
    ToldLine,
    Weekday,
    name_from_id,
)

# A made-up job codes in no repository.
NO_REPOS = None
PAUSED_AT = "2026-11-01T00:00:00.000Z"
BRIEF = "Read my notes folder and tell me what I left open yesterday."


def job(
    job_id: str = "morning-notes",
    *,
    times: tuple[str, ...] | None = None,
    days: tuple[Weekday, ...] | None = None,
    every_minutes: int | None = None,
    once: str | None = None,
    zone: str = "UTC",
    catch_up_hours: int = 12,
    paused: bool = False,
    channel: str = "telegram",
) -> ScheduledJob:
    start: Start = AtTimes(times or ("07:30",), days or WEEKDAYS)
    if every_minutes is not None:
        start = Every(every_minutes)
    elif once is not None:
        start = Once(once)
    return ScheduledJob(
        id=job_id,
        name=name_from_id(job_id),
        zone=zone,
        starts=(start,),
        told=(ToldLine(BRIEF),),
        channel="terminal" if channel == "terminal" else "telegram",
        catch_up_hours=catch_up_hours,
        max_steps=30,
        max_seconds=600,
        max_micro_dollars=1_000_000,
        paused_at=PAUSED_AT if paused else None,
    )


def jobs_of(*jobs: ScheduledJob, zone: str = "UTC") -> tuple[ScheduledJob, ...]:
    """Give the jobs with their times in `zone`."""
    return tuple(dataclasses.replace(job, zone=zone) for job in jobs)


def paused(found: ScheduledJob) -> ScheduledJob:
    return dataclasses.replace(found, paused_at=PAUSED_AT)


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)
