"""A job's run: the brief put in the inbox, and how its occurrence settles.

Every function here is pure: the service reads the ledger, the inbox, the
log and the outbox, and writes what these give.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.core.event_types import APPROVAL_EXPIRED
from lamplighter.core.progress_text import open_run_id
from lamplighter.core.run_view import view_of
from lamplighter.ports import (
    JOBS_CHANNEL,
    NOTHING_NEW,
    RUN_END,
    RUN_STARTED,
    WAKE_CHECKED,
    Event,
    Failure,
    Inbound,
    OccurrenceRow,
    OccurrenceState,
    OutboxRow,
    ScheduledJob,
    Sender,
    closed_out_id,
    job_from_json,
    out_id_for,
)

# The sender of every job's brief: the service itself, which you set up.
JOB_SENDER = Sender(id="jobs", verified=True)
_MODE_WORDS = {"on_time": "on time", "catch_up": "as a catch-up"}


@dataclass(frozen=True, slots=True)
class Settled:
    """The state an occurrence moves to, with its reason."""

    state: OccurrenceState
    reason: str | None


def job_of(row: OccurrenceRow) -> tuple[ScheduledJob, ZoneInfo]:
    """Give the job a row was written for, and the zone of its times."""
    job, zone = job_from_json(row.job_json)
    return job, ZoneInfo(zone)


def job_inbound(row: OccurrenceRow) -> Inbound:
    """Give the inbox row that starts a claimed occurrence's run.

    Its native id is the occurrence's key, so a start that puts it again
    after a kill puts the same row, which the inbox keeps once.
    """
    if row.session_id is None or row.mode is None:
        raise ValueError("only a claimed occurrence starts a run")
    job, zone = job_of(row)
    return Inbound(
        channel=JOBS_CHANNEL,
        native_id=row.key,
        conversation=row.session_id,
        sender=JOB_SENDER,
        kind="message",
        text=f"{first_line(row, job, zone)}\n{job.brief}",
        sent_at=row.due_at,
        received_at=row.claimed_at,
        outside=job.outside,
        private=job.private,
    )


def first_line(row: OccurrenceRow, job: ScheduledJob, zone: ZoneInfo) -> str:
    """Give the line before a job's brief: what runs, when, and that nobody watches."""
    due = _local(row.due_at, zone)
    run_at = _local(row.claimed_at, zone)
    mode = _MODE_WORDS[row.mode or "on_time"]
    return (
        f"[Scheduled job {job.id}, due {due:%Y-%m-%d %H:%M} {zone.key}, run at"
        f" {run_at:%H:%M} {mode}. Nobody is watching. A question for a yes waits"
        f" up to {job.wait_hours} hours.]"
    )


def result_waiting_line(row: OccurrenceRow, zone: ZoneInfo) -> str:
    """Give the line an attaching chat shows for a job's result that waits for it."""
    due = _local(row.due_at, zone)
    return (
        f"[Job {row.job_id}, due {due:%Y-%m-%d %H:%M}, has a result waiting. Read"
        f" it with: lamplighter chat --session {row.session_id}]"
    )


def run_is_open(events: Sequence[Event]) -> bool:
    """Say whether an occurrence's session has a run that has not ended.

    A session that has not started its run yet counts as open, so a kill
    between the claim and the run, or between the wake test and the run,
    does not let the next occurrence of the job start beside it. One whose
    wake test found nothing new will start no run of the job's, so it is not.
    """
    if _found_nothing_new(events):
        return False
    if not any(event.type == RUN_STARTED for event in events):
        return True
    return open_run_id(events) is not None


def settle(
    row: OccurrenceRow, events: Sequence[Event], outbox_rows: Sequence[OutboxRow]
) -> Settled | None:
    """Give the state an unsettled occurrence moves to now, or None for no change.

    `events` is its session's whole log and `outbox_rows` that session's
    rows of the outbox. A wake test that found nothing new used the job's
    message up, so the occurrence is skipped, whatever run of yours came
    after it in the session. Otherwise the run read is the session's
    first, which the job's message started: from its `run_started` to the
    first `run_end` after it.
    """
    if _found_nothing_new(events):
        return Settled("skipped", NOTHING_NEW)
    run = _first_run(events)
    if run is None:
        return None
    ended = run[-1] if run[-1].type == RUN_END else None
    if ended is None:
        return _while_open(row, events)
    if any(event.type == APPROVAL_EXPIRED for event in run):
        return Settled("expired", None)
    return _after_end(row, run, ended, outbox_rows)


def _found_nothing_new(events: Sequence[Event]) -> bool:
    # A job's session holds one wake check at most: the one of its message.
    return any(
        event.type == WAKE_CHECKED and event.payload.get("result") == "nothing_new"
        for event in events
    )


def _while_open(row: OccurrenceRow, events: Sequence[Event]) -> Settled | None:
    view = view_of(events)
    if isinstance(view, Failure):
        # The worker fails on the same events: the row waits for a fix.
        return None
    state: OccurrenceState = "waiting" if view.open_requests else "running"
    return None if state == row.state else Settled(state, None)


def _after_end(
    row: OccurrenceRow,
    run: Sequence[Event],
    ended: Event,
    outbox_rows: Sequence[OutboxRow],
) -> Settled | None:
    reason = _text(ended, "reason")
    detail = _text(ended, "detail")
    if (reason, detail) == ("limit", "daily_cap"):
        return Settled("refused", "daily_cap")
    job, _ = job_of(row)
    if job.private and (reason, detail) == ("failed", "no_model"):
        return Settled("refused", "local_model_down")
    if reason != "done":
        return Settled("failed", f"{reason}:{detail}" if detail else reason)
    ours = _of_run(row, run, outbox_rows)
    given_up = [out for out in ours if out.state == "given_up"]
    if given_up:
        return Settled("delivery_failed", given_up[0].reason)
    if all(out.state == "sent" for out in ours):
        return Settled("ok", None)
    # Delivery is still going on.
    return None


def _first_run(events: Sequence[Event]) -> Sequence[Event] | None:
    start = next((n for n, e in enumerate(events) if e.type == RUN_STARTED), None)
    if start is None:
        return None
    for place in range(start + 1, len(events)):
        if events[place].type == RUN_END:
            return events[start : place + 1]
    return events[start:]


def _of_run(
    row: OccurrenceRow, run: Sequence[Event], outbox_rows: Sequence[OutboxRow]
) -> list[OutboxRow]:
    # The rows whose out id is worked out from an event of the run, oldest
    # first, as the outbox gives them.
    session_id = row.session_id or ""
    ids = {out_id_for(session_id, event.seq) for event in run}
    ids |= {closed_out_id(session_id, event.seq) for event in run}
    return [out for out in outbox_rows if out.out_id in ids]


def _local(at: str, zone: ZoneInfo) -> datetime:
    return datetime.fromisoformat(at).astimezone(zone)


def _text(event: Event, name: str) -> str:
    value = event.payload.get(name)
    return value if isinstance(value, str) else ""
