"""Whether a session is private: from its own events, and from what you set since."""

from collections.abc import Sequence

from lamplighter.core.event_types import PRIVACY_CHANGED
from lamplighter.ports import RUN_STARTED, Event, EventLog, Failure, side_log_id
from lamplighter.ports.json_value import JsonObject


def session_is_private(events: Sequence[Event]) -> bool:
    """Say whether any run of the session was started as private.

    It is what the session's own events say, whatever you set later: some
    of what they hold was never sent off this Mac. `private_now` says
    whether its next run is private.
    """
    return any(
        event.type == RUN_STARTED and event.payload.get("private") is True
        for event in events
    )


async def private_now(
    session_id: str, events: Sequence[Event], log: EventLog
) -> bool | Failure:
    """Say whether the session is private now, so its next run is too.

    What you set last holds, until a run is started as private after it. A
    session you never set is private once a run of it was. `events` are the
    session's own.
    """
    side = await log.read(side_log_id(session_id), 0)
    if isinstance(side, Failure):
        return side
    for event in reversed(side):
        if event.type == PRIVACY_CHANGED:
            changed = privacy_change(event.payload, session_id)
            if changed is not None:
                since = [own for own in events if own.pos > event.pos]
                return changed or session_is_private(since)
    return session_is_private(events)


def privacy_change(payload: JsonObject, session_id: str) -> bool | None:
    """Give what a `privacy_changed` sets this session to, or None if it is not one."""
    to = payload.get("to")
    if payload.get("session") != session_id or not isinstance(to, bool):
        return None
    return to
