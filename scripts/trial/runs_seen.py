"""What the trial's store shows of a run: its model calls, and the messages answered.

Each reads a store read whole, read-only, while the service runs.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import cast

from lamplighter.ports import Event, inbound_event_id
from tests.invariants import InboxRow, Saved, of

# A row still to be sent, being sent, or that the channel would never take.
_UNSENT = ("pending", "sending", "given_up")


def run_of(events: Sequence[Event], cause: str) -> list[Event]:
    """Give the run a message started, from its `run_started`, or no events.

    It ends at the run's `run_end`, or at the log's end while it is open.
    """
    started = next((e.seq for e in of(events, "run_started") if e.cause == cause), None)
    if started is None:
        return []
    run: list[Event] = []
    for event in events:
        if event.seq < started:
            continue
        run.append(event)
        if event.type == "run_end":
            break
    return run


def job_run(saved: Saved, job_id: str, due: datetime) -> list[Event]:
    """Give the run of the job's occurrence due at `due`, or no events before it starts.

    An occurrence of the same job from an earlier session, still in the
    store, is not it.
    """
    row = next(
        (
            r
            for r in saved.occurrences
            if r.job_id == job_id and datetime.fromisoformat(r.due_at) == due
        ),
        None,
    )
    if row is None or row.session_id is None:
        return []
    events = saved.events.get(row.session_id, ())
    starts = of(events, "run_started")
    return run_of(events, starts[0].cause or "") if starts else []


def asked_model(run: Sequence[Event]) -> bool:
    """Say whether a run has made its first model call."""
    return any(e.type == "model_request" for e in run)


def call_open_at(run: Sequence[Event], when: datetime) -> bool:
    """Say whether a run had a model call open at `when`, by its events' saved times."""
    open_ = False
    for event in run:
        if datetime.fromisoformat(event.at) > when:
            break
        if event.type == "model_request":
            open_ = True
        elif event.type == "model_response":
            open_ = False
    return open_


def call_failures(run: Sequence[Event]) -> list[str]:
    """Give the kind of failure each of a run's model calls ended with, in order.

    A call that ended well gives none.
    """
    kinds: list[str] = []
    for event in of(run, "model_response"):
        # A saved reply's `end` is its StopEvent or its ErrorEvent.
        end = event.payload.get("end")
        if isinstance(end, dict) and end.get("kind") == "error":
            failure = cast(dict[str, object], end).get("failure")
            if isinstance(failure, dict):
                kinds.append(str(cast(dict[str, object], failure).get("kind")))
    return kinds


def phone_messages(saved: Saved, before: frozenset[str]) -> list[InboxRow]:
    """Give the messages from Telegram in the inbox whose ids are not in `before`."""
    return [
        row
        for row in saved.inbox
        if row.inbound.channel == "telegram"
        and row.inbound.kind == "message"
        and row.inbound.native_id not in before
    ]


def answered(saved: Saved, row: InboxRow) -> bool:
    """Say whether a message's run has ended, with no row of its session unsent.

    A message may start its run or join one already open, so the run is
    found by the message's own `user_message` event, not by its cause.
    """
    if row.routed is None:
        return False
    session_id = row.routed[0]
    events = saved.events.get(session_id, ())
    message_id = inbound_event_id(row.inbound.channel, row.inbound.native_id)
    taken = next(
        (e.seq for e in of(events, "user_message") if e.event_id == message_id),
        None,
    )
    if taken is None:
        return False
    ended = any(e.seq > taken for e in of(events, "run_end"))
    unsent = any(
        r.out.session_id == session_id and r.state in _UNSENT for r in saved.outbox
    )
    return ended and not unsent
