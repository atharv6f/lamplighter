"""Carries out the use of a waiting row that is not taken as an answer.

The notice goes into the outbox before anything is saved, under an id
worked out from the row itself and the notice's words. A kill between the
two makes the same move on the next pass, and the outbox keeps one copy.
When the next pass finds the question closed meanwhile, its notice says
so under its own id, so the two never clash.
"""

from collections.abc import Sequence

from lamplighter.core.button_answers import (
    late_answer_text,
    not_taken_text,
    pressed_text,
)
from lamplighter.core.event_types import ANSWER_NOT_TAKEN
from lamplighter.core.next_move import DropPress, UseUp
from lamplighter.core.routing import use_up_with_no_run
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_view import RunView
from lamplighter.ports import (
    SUB_RUN_CHANNEL,
    Event,
    Failure,
    Inbound,
    JsonObject,
    Outbound,
    closed_answer_out_id,
    inbound_event_id,
    not_taken_out_id,
    utc_text,
)


async def use_up(
    session_id: str,
    view: RunView,
    move: UseUp,
    events: Sequence[Event],
    deps: Deps,
) -> Failure | None:
    """Tell you why the row was not taken, then save `answer_not_taken` with its id.

    The event carries the row's own id, so the row is marked as used on
    the next pass, as a message saved in the log is.
    """
    inbound = move.row.inbound
    event_id = inbound_event_id(inbound.channel, inbound.native_id)
    text = not_taken_text(move.reason, inbound.approval_id, move.open_id, events)
    notice = Outbound(
        out_id=not_taken_out_id(session_id, event_id, text),
        session_id=session_id,
        kind="notice",
        text=text,
    )
    queued = await deps.outbox.enqueue(notice)
    if isinstance(queued, Failure):
        return queued
    payload: JsonObject = {"approval_id": move.open_id, "reason": move.reason}
    at = utc_text(deps.clock.now())
    event = in_run(view, at, ANSWER_NOT_TAKEN, payload, event_id=event_id)
    saved = await deps.log.append(session_id, (event,), view.last_seq)
    return saved if isinstance(saved, Failure) else None


async def drop_press(
    session_id: str,
    view: RunView,
    move: DropPress,
    events: Sequence[Event],
    deps: Deps,
) -> Failure | None:
    """Tell you the press changed nothing, then use its row up with no run."""
    inbound = move.row.inbound
    notice = Outbound(
        out_id=closed_answer_out_id(inbound.channel, inbound.native_id),
        session_id=session_id,
        kind="notice",
        text=pressed_text(inbound.approval_id, events),
    )
    queued = await deps.outbox.enqueue(notice)
    if isinstance(queued, Failure):
        return queued
    return await use_up_with_no_run(
        session_id, view, (move.row,), move.new_session, deps
    )


def late_notice(
    root: str, inbound: Inbound, events: Sequence[Event]
) -> Outbound | None:
    """Give the notice for a row of a sub-run's child used up once it is done, or None.

    Only your answer is routed to a child from your channels, so only it
    is told: a row from its parent is used up with nothing said. The notice
    goes under `root`, the session you talk to, and is keyed by the row, as
    a press for a session with no run open is: so a kill before the row is
    used up puts the same notice again, which the outbox keeps once.
    `events` is the child's log, which says how a pressed question closed.
    """
    if inbound.channel == SUB_RUN_CHANNEL:
        return None
    return Outbound(
        out_id=closed_answer_out_id(inbound.channel, inbound.native_id),
        session_id=root,
        kind="notice",
        text=late_answer_text(inbound, events),
    )
