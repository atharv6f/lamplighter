"""Whether what a session holds is kept from the models that aren't on this Mac.

A run that is set to start on a model on this Mac is saved as `private`, and so
is every later run of its session, until you send the chat to another model.
"""

from collections.abc import Sequence

from lamplighter.core.event_types import CHAT_SENT_OUT, PRIVACY_CHANGED
from lamplighter.core.progress_text import open_run_id
from lamplighter.ports import RUN_STARTED, Event, EventLog, Failure, side_log_id
from lamplighter.ports.json_value import JsonObject


def session_is_private(events: Sequence[Event]) -> bool:
    """Say whether any run of the session was kept on this Mac.

    It is what every other session goes by. Your yes to send this chat to a
    model elsewhere is for this chat alone, so it changes nothing here.
    """
    return any(_began_private(event) for event in events)


async def private_now(
    session_id: str, events: Sequence[Event], log: EventLog
) -> bool | Failure:
    """Say whether what the session holds must stay on this Mac in its next run.

    It must once a run of it was kept, until you sent the chat out after it.
    A chat whose old Private switch was turned on is kept from then on too.
    Turning that switch off was no yes to send anything, so it counts for
    nothing. `events` are the session's own.
    """
    side = await log.read(side_log_id(session_id), 0)
    if isinstance(side, Failure):
        return side
    sent_at = max(
        (event.pos for event in side if is_sent_out(event, session_id)), default=0
    )
    since = [event for event in (*events, *side) if event.pos > sent_at]
    return any(
        _began_private(event) or _switched_on(event, session_id) for event in since
    )


async def sent_out_at(session_id: str, log: EventLog) -> str | None | Failure:
    """Give when you last said yes to send all of this chat elsewhere, or None."""
    side = await log.read(side_log_id(session_id), 0)
    if isinstance(side, Failure):
        return side
    said = [event.at for event in side if is_sent_out(event, session_id)]
    return said[-1] if said else None


def open_run_is_private(events: Sequence[Event]) -> bool | None:
    """Say whether the session's open run is kept, or None with none open.

    A run keeps to what it began as, whatever you choose while it is open.
    """
    run_id = open_run_id(events)
    if run_id is None:
        return None
    return any(event.run_id == run_id and _began_private(event) for event in events)


def is_sent_out(event: Event, session_id: str) -> bool:
    """Say whether the event is your yes to send all of this chat elsewhere."""
    return event.type == CHAT_SENT_OUT and event.payload.get("session") == session_id


def privacy_change(payload: JsonObject, session_id: str) -> bool | None:
    """Give what a `privacy_changed` sets this session to, or None if it is not one."""
    to = payload.get("to")
    if payload.get("session") != session_id or not isinstance(to, bool):
        return None
    return to


def _began_private(event: Event) -> bool:
    return event.type == RUN_STARTED and event.payload.get("private") is True


def _switched_on(event: Event, session_id: str) -> bool:
    return (
        event.type == PRIVACY_CHANGED
        and privacy_change(event.payload, session_id) is True
    )
