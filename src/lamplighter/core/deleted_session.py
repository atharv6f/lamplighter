"""What the service's own session saves when a session goes, or comes back."""

from collections.abc import Sequence

from lamplighter.core.event_types import (
    READ_VERSION,
    SESSION_BROUGHT_BACK,
    SESSION_DELETED,
    SESSION_EMPTIED,
    SESSION_STARTED,
)
from lamplighter.ports import (
    JsonObject,
    NewEvent,
    ServiceEvents,
    service_session_id,
)

# The service's own session belongs to no chat, so its first event names
# this channel, which no message ever comes in on.
SERVICE_CHANNEL = "service"


def service_session_started(at: str) -> NewEvent:
    """Give the first event of the service's own session.

    The store writes it only when that session has no event yet.
    """
    return NewEvent(
        type=SESSION_STARTED,
        v=READ_VERSION[SESSION_STARTED],
        payload={
            "channel": SERVICE_CHANNEL,
            "conversation": service_session_id(),
            "mode": None,
        },
        at=at,
    )


def session_deleted(session_id: str, events: int, at: str) -> ServiceEvents:
    """Say that a session was deleted, with how many events it held.

    It never holds a name or a word of the session.
    """
    return _saved(SESSION_DELETED, {"session": session_id, "events": events}, at)


def session_brought_back(session_id: str, at: str) -> ServiceEvents:
    """Say that a deleted session is back, with every event it held."""
    return _saved(SESSION_BROUGHT_BACK, {"session": session_id}, at)


def sessions_emptied(session_ids: Sequence[str], at: str) -> ServiceEvents | None:
    """Say of each deleted session that nothing is left of it. None for no session."""
    events = tuple(
        _event(SESSION_EMPTIED, {"session": each}, at) for each in session_ids
    )
    return ServiceEvents(service_session_started(at), events) if events else None


def _saved(kind: str, payload: JsonObject, at: str) -> ServiceEvents:
    return ServiceEvents(service_session_started(at), (_event(kind, payload, at),))


def _event(kind: str, payload: JsonObject, at: str) -> NewEvent:
    return NewEvent(type=kind, v=READ_VERSION[kind], payload=payload, at=at)
