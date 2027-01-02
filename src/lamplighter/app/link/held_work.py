"""The work held now because all work is kept on this Mac, read from the log."""

import hashlib
from collections.abc import Sequence

from lamplighter.core import catch_up_ends, job_of
from lamplighter.core.event_types import OUTWARD_HELD
from lamplighter.core.hold_step import wants_text
from lamplighter.core.link import marked
from lamplighter.core.run_view import OpenCall, RunView, view_of
from lamplighter.ports import (
    Event,
    EventLog,
    Failure,
    JobLedger,
    canonical_json,
    owner_wire,
)
from lamplighter.ports.owner_records import HeldWork, JobName


async def held_work(log: EventLog, jobs: JobLedger) -> tuple[HeldWork, ...] | Failure:
    """Give each session's held call, oldest hold first.

    Only a session with a run open can hold one, so only those are read. A
    child's hold is shown as its parent's, which is the session you know.
    A job's held call names the job and when it is given up.
    """
    open_ = await log.sessions("unfinished")
    if isinstance(open_, Failure):
        return open_
    found: list[HeldWork] = []
    for info in open_:
        events = await log.read(info.session_id, 0)
        if isinstance(events, Failure):
            return events
        held = await _held_of(info.session_id, events, jobs)
        if isinstance(held, Failure):
            return held
        if held is not None:
            found.append(held)
    return tuple(sorted(found, key=lambda work: (work.since, work.session or "")))


async def _held_of(
    session_id: str, events: Sequence[Event], jobs: JobLedger
) -> HeldWork | None | Failure:
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    call = _held_call(view)
    if call is None or call.held_at is None:
        return None
    session = view.parent_session or session_id
    wants = marked(_wants(events, call), "model")
    row = await jobs.of_session(session)
    if isinstance(row, Failure):
        return row
    if row is None:
        return HeldWork(session=session, wants=wants, since=call.held_at)
    job = job_of(row)
    lapses_at = catch_up_ends(row.due_at, job.catch_up_hours)
    return HeldWork(
        session=session,
        job=JobName(job=row.job_id, kept_here=job.kept_here, rehearsal=False),
        wants=wants,
        since=call.held_at,
        lapses_at=lapses_at,
    )


def _held_call(view: RunView) -> OpenCall | None:
    # Calls run in order, so only the first open call can be held.
    return view.open_calls[0] if view.open_calls else None


def _wants(events: Sequence[Event], call: OpenCall) -> str:
    # The tool and its target, as the hold saved them: the model chose the
    # target, so it is shown as the model's words.
    for event in reversed(events):
        payload = event.payload
        if event.type == OUTWARD_HELD and payload.get("call_id") == call.call.id:
            return wants_text(str(payload["tool"]), str(payload["target"]))
    raise ValueError(f"the held call {call.call.id} has no hold saved")


def held_hash(held: Sequence[HeldWork]) -> str:
    """Give the mark of exactly this list, which a yes to let it go is bound to."""
    wire = [owner_wire.to_wire(work) for work in held]
    return hashlib.sha256(canonical_json(wire).encode("utf-8")).hexdigest()
