"""The service's status as the owner link gives it, from the facts the status text uses.

The text and the record are made from one gathering of facts, so the
terminal's status line and the app's status page never disagree.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.core.day_tally import next_midnight
from lamplighter.core.link.marked_text import marked
from lamplighter.core.status_text import (
    Asking,
    Health,
    JobName,
    NextJob,
    StatusFacts,
    Working,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports import utc_text


def status_record(
    facts: StatusFacts, reading: bool, results_waiting: int, keep_here: bool
) -> records.Status:
    """Give the status record of these facts.

    `reading` says the service is still noting the runs a kill left open.
    `results_waiting` counts the messages to you no client has shown yet,
    and `keep_here` is the setting that keeps all work on this Mac.
    """
    return records.Status(
        state=_state(facts.safe_mode, reading),
        now=utc_text(facts.now),
        up_since=utc_text(facts.up_since),
        safe_mode=_safe_mode(facts),
        working=tuple(_working(working) for working in facts.working),
        asking=tuple(_asking(asking) for asking in facts.asking),
        today=_today(facts),
        phone=records.PhoneFacts(
            set_up=facts.telegram_set_up,
            stopped=_harness(facts.telegram_stopped),
            taken_since=facts.telegram_taken_since,
            from_others=facts.from_others,
        ),
        heartbeat=records.HeartbeatFacts(
            set_up=facts.heartbeat_set_up, last_ping=_time(facts.last_ping)
        ),
        programs=tuple(_program(health) for health in facts.health),
        next_jobs=tuple(_next_job(next_job) for next_job in facts.next_jobs),
        jobs_problem=_harness(facts.jobs_problem),
        unused_copies=facts.unused_copies,
        results_waiting=results_waiting,
        keep_here=keep_here,
        paused_since=facts.paused_since,
    )


def _state(safe_mode: bool, reading: bool) -> records.ServiceState:
    # Safe mode never notes open runs, since it runs nothing.
    if safe_mode:
        return "safe_mode"
    return "reading" if reading else "serving"


def _safe_mode(facts: StatusFacts) -> records.SafeModeFacts | None:
    if not facts.safe_mode:
        return None
    # Safe mode is chosen as the service starts, so it began then.
    return records.SafeModeFacts(
        since=utc_text(facts.up_since), kept_messages=facts.kept_messages
    )


def _today(facts: StatusFacts) -> records.DayUse:
    # The count starts again at the next midnight of the zone that turns
    # the day. The day is the one counted, not today's by `now`.
    day = facts.counted_day
    return records.DayUse(
        day=day,
        resets_at=next_midnight(day, ZoneInfo(facts.counted_zone)),
        spent=facts.spent_micro_dollars,
        cap=facts.cap_micro_dollars,
        unpriced_calls=facts.unpriced_calls,
        runs=facts.runs,
        cap_runs=facts.cap_runs,
    )


def _working(working: Working) -> records.Working:
    return records.Working(
        session=working.session_id,
        step=working.step,
        since=working.since,
        job=_job(working.job),
    )


def _asking(asking: Asking) -> records.Asking:
    return records.Asking(
        question=asking.question,
        session=asking.session_id,
        tool=asking.tool,
        closes_at=asking.closes_at,
        job=_job(asking.job),
    )


def _program(health: Health) -> records.Program:
    return records.Program(name=health.name, down_since=_time(health.down_since))


def _next_job(next_job: NextJob) -> records.NextJob:
    # A private job is named here: the link never leaves this Mac.
    return records.NextJob(job=_job_name(next_job.job), at=utc_text(next_job.at))


def _job(job: JobName | None) -> records.JobName | None:
    return None if job is None else _job_name(job)


def _job_name(job: JobName) -> records.JobName:
    return records.JobName(job=job.job_id, private=job.private, rehearsal=job.rehearsal)


def _harness(text: str | None) -> records.MarkedText | None:
    # A line the service wrote about its own state. A jobs file's line may
    # quote a key from the file, so its unseen characters are marked.
    return None if text is None else marked(text, "harness")


def _time(moment: datetime | None) -> str | None:
    return None if moment is None else utc_text(moment)
