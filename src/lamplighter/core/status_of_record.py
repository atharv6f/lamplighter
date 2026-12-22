"""The status's facts, worked out again from the link's status record.

The terminal draws the service's status from the same record the app
reads, with your settings for the zone, so its lines are the ones the
service wrote before the terminal moved onto the link. Pure.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.core.status_text import (
    Asking,
    Health,
    JobName,
    NextJob,
    StatusFacts,
    Working,
)
from lamplighter.ports import owner_records as records

_UTC = "UTC"


def status_facts_of(
    status: records.Status, settings: records.OwnerSettings
) -> StatusFacts:
    """Give the facts the status's lines are written from.

    Times are shown in your zone, or in UTC when you set none. The day
    the spend is counted for turns at your midnight only when you asked
    it to, as the service counts it.
    """
    zone = _UTC if settings.zone is None else settings.zone
    today = status.today
    phone = status.phone
    return StatusFacts(
        now=_moment(status.now),
        zone=ZoneInfo(zone),
        safe_mode=status.safe_mode is not None,
        up_since=_moment(status.up_since),
        working=tuple(_working(one) for one in status.working),
        asking=tuple(_asking(one) for one in status.asking),
        spent_micro_dollars=today.spent,
        cap_micro_dollars=today.cap,
        counted_day=today.day,
        counted_zone=zone if settings.day_follows_zone else _UTC,
        runs=today.runs,
        cap_runs=today.cap_runs,
        unpriced_calls=today.unpriced_calls,
        telegram_set_up=phone.set_up,
        telegram_stopped=None if phone.stopped is None else phone.stopped.text,
        telegram_taken_since=phone.taken_since,
        from_others=phone.from_others,
        heartbeat_set_up=status.heartbeat.set_up,
        last_ping=_maybe(status.heartbeat.last_ping),
        health=tuple(
            Health(program.name, _maybe(program.down_since))
            for program in status.programs
        ),
        next_jobs=tuple(
            NextJob(_job(next_job.job), _moment(next_job.at))
            for next_job in status.next_jobs
        ),
        jobs_problem=None if status.jobs_problem is None else status.jobs_problem.text,
        unused_copies=status.unused_copies,
        kept_messages=0 if status.safe_mode is None else status.safe_mode.kept_messages,
    )


def _working(working: records.Working) -> Working:
    return Working(
        working.session, working.step, working.since, _maybe_job(working.job)
    )


def _asking(asking: records.Asking) -> Asking:
    return Asking(
        asking.tool,
        asking.session,
        asking.closes_at,
        asking.question,
        _maybe_job(asking.job),
    )


def _maybe_job(job: records.JobName | None) -> JobName | None:
    return None if job is None else _job(job)


def _job(job: records.JobName) -> JobName:
    return JobName(job.job, job.private, job.rehearsal)


def _maybe(time: records.Time | None) -> datetime | None:
    return None if time is None else _moment(time)


def _moment(time: records.Time) -> datetime:
    # The record's times are UTC, written with a Z, which Python reads.
    return datetime.fromisoformat(time)
