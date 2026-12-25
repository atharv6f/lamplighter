"""Made-up jobs for the tests of the schedule, the tick and the run ledger."""

import dataclasses
from datetime import UTC, datetime

from lamplighter.ports import WEEKDAYS, JobLimits, JobsFile, ScheduledJob, Weekday

# The run settings' limits the made-up jobs are read within: the budgets
# `job` gives each one.
RUN_LIMITS = JobLimits(max_steps=30, max_seconds=600, max_micro_dollars=1_000_000)


def job(
    job_id: str = "morning-notes",
    *,
    times: tuple[str, ...] | None = None,
    days: tuple[Weekday, ...] | None = None,
    every_minutes: int | None = None,
    once: str | None = None,
    catch_up_hours: int = 12,
    enabled: bool = True,
    channel: str = "telegram",
) -> ScheduledJob:
    if times is None and every_minutes is None and once is None:
        times = ("07:30",)
    return ScheduledJob(
        id=job_id,
        times=times,
        days=(days or WEEKDAYS) if times is not None else None,
        every_minutes=every_minutes,
        once=once,
        brief="Read my notes folder and tell me what I left open yesterday.",
        channel="terminal" if channel == "terminal" else "telegram",
        private=False,
        outside=False,
        catch_up_hours=catch_up_hours,
        wait_hours=72,
        max_steps=30,
        max_seconds=600,
        max_micro_dollars=1_000_000,
        enabled=enabled,
        check="claims",
        wake_test=None,
        wake_on_change=None,
    )


def jobs_file(*jobs: ScheduledJob, zone: str = "UTC") -> JobsFile:
    return JobsFile(zone=zone, jobs=jobs, hash="a" * 64)


def disabled(found: ScheduledJob) -> ScheduledJob:
    return dataclasses.replace(found, enabled=False)


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)
