"""A job's run: the brief put in the inbox, and how its occurrence settles.

Every function here is pure: the service reads the ledger, the inbox, the
log and the outbox, and writes what these give.
"""

import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.core.event_types import APPROVAL_EXPIRED, CHECK_VERDICT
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
    RepairOf,
    ScheduledJob,
    Sender,
    closed_out_id,
    job_from_json,
    out_id_for,
)

# How many repairs a job's failed check may start, so an occurrence has
# three attempts at most.
MAX_REPAIRS = 2
# The sender of every job's brief: the service itself, which you set up.
JOB_SENDER = Sender(id="jobs", verified=True)
_MODE_WORDS = {"on_time": "on time", "catch_up": "as a catch-up"}


@dataclass(frozen=True, slots=True)
class Settled:
    """The state an occurrence moves to, with its reason."""

    state: OccurrenceState
    reason: str | None


@dataclass(frozen=True, slots=True)
class Repair:
    """The occurrence stays as it is, and its next repair's brief is put.

    `attempt` is the repair's, 1 or 2, and `verdict_seq` the seq of the
    failed verdict it answers.
    """

    attempt: int
    verdict_seq: int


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


def repair_inbound(row: OccurrenceRow, repair: Repair) -> Inbound:
    """Give the inbox row that starts a repair of a claimed occurrence's run.

    Its native id is the occurrence's key and the repair's attempt, so
    settling again after a kill puts the same row, which the inbox keeps
    once. It is seen when the occurrence was claimed, as its first
    attempt's row is, so the reply's stamp says on time or catch-up alike.
    """
    first = job_inbound(row)
    job, zone = job_of(row)
    due = _local(row.due_at, zone)
    line = (
        f"[Repair {repair.attempt} of {MAX_REPAIRS} for scheduled job {job.id},"
        f" due {due:%Y-%m-%d %H:%M} {zone.key}. The check {job.check} failed on"
        " the last attempt. Do the task again from the brief. The same check"
        " will judge the new result.]"
    )
    return dataclasses.replace(
        first,
        native_id=f"{row.key}#repair-{repair.attempt}",
        text=f"{line}\n{job.brief}",
        repair=RepairOf(repair.attempt, repair.verdict_seq),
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
    """Say whether an occurrence's session has a run that has not ended, or will have.

    A session that has not started its run yet counts as open, so a kill
    between the claim and the run, or between the wake test and the run,
    does not let the next occurrence of the job start beside it. So does
    one whose last attempt failed its check with a repair left, so the gap
    before the repair's run lets no next occurrence in. One whose wake test
    found nothing new will start no run of the job's, so it is not.
    """
    if _found_nothing_new(events):
        return False
    if not any(event.type == RUN_STARTED for event in events):
        return True
    chain = _chain(events)
    return open_run_id(events) is not None or (
        bool(chain) and _repair_after(chain[-1]) is not None
    )


def settle(
    row: OccurrenceRow, events: Sequence[Event], outbox_rows: Sequence[OutboxRow]
) -> Settled | Repair | None:
    """Give the state an unsettled occurrence moves to now, a repair, or None.

    `events` is its session's whole log and `outbox_rows` that session's
    rows of the outbox. A wake test that found nothing new used the job's
    message up, so the occurrence is skipped, whatever run of yours came
    after it in the session. Otherwise the run read is the chain's last
    attempt: the job's own run, then its repairs. Runs of yours in the
    session are no attempt, and change nothing. An attempt that ended
    `done` with a failed check and a repair left gives `Repair`, and the
    row stays as it is. None is for no change.
    """
    if _found_nothing_new(events):
        return Settled("skipped", NOTHING_NEW)
    chain = _chain(events)
    if not chain:
        return None
    run = chain[-1]
    ended = run[-1] if run[-1].type == RUN_END else None
    if ended is None:
        return _while_open(row, events)
    repair = _repair_after(run)
    if repair is not None:
        return repair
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
    # A repair was started because the local model did answer the first.
    first = _attempt_of(run[0]) == 0
    if job.private and first and (reason, detail) == ("failed", "no_model"):
        return Settled("refused", "local_model_down")
    if reason != "done":
        return Settled("failed", f"{reason}:{detail}" if detail else reason)
    ours = _of_run(row, run, outbox_rows)
    given_up = [out for out in ours if out.state == "given_up"]
    if given_up:
        return Settled("delivery_failed", given_up[0].reason)
    if not all(out.state == "sent" for out in ours):
        # Delivery is still going on.
        return None
    verdict = _verdict_of(run)
    if verdict is not None and verdict.payload.get("outcome") == "fail":
        # The last attempt's reply reached you, and its check failed.
        return Settled("failed", f"check:{_text(verdict, 'check_id')}")
    return Settled("ok", None)


def _chain(events: Sequence[Event]) -> list[Sequence[Event]]:
    # The job's own run, then its repairs, in the order of their attempts,
    # each from its `run_started` to its `run_end`, or to the log's end
    # while it is open. A run of yours in the session is in no chain.
    runs: list[Sequence[Event]] = []
    start: int | None = None
    for place, event in enumerate(events):
        if event.type == RUN_STARTED:
            start = place
        elif event.type == RUN_END and start is not None:
            runs.append(events[start : place + 1])
            start = None
    if start is not None:
        runs.append(events[start:])
    chain = [run for run in runs if _text(run[0], "trigger") in ("job", "repair")]
    chain.sort(key=lambda run: _attempt_of(run[0]))
    attempts = [_attempt_of(run[0]) for run in chain]
    if len(set(attempts)) != len(attempts):
        # The inbox keeps one row for each repair's attempt.
        raise ValueError("two runs of a job's occurrence have the same attempt")
    return chain


def _repair_after(run: Sequence[Event]) -> Repair | None:
    # Only an attempt that ended done can be judged, and only a fail with a
    # repair left is repaired.
    if run[-1].type != RUN_END or _text(run[-1], "reason") != "done":
        return None
    attempt = _attempt_of(run[0])
    verdict = _verdict_of(run)
    if verdict is None or verdict.payload.get("outcome") != "fail":
        return None
    if attempt >= MAX_REPAIRS:
        return None
    return Repair(attempt + 1, verdict.seq)


def _verdict_of(run: Sequence[Event]) -> Event | None:
    return next((event for event in run if event.type == CHECK_VERDICT), None)


def _attempt_of(started: Event) -> int:
    # Read through the upcasters, every `run_started` holds its attempt.
    found = started.payload.get("attempt")
    if not isinstance(found, int):
        raise ValueError("a run_started holds no attempt")
    return found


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
