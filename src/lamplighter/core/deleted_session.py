"""What the service's own session saves when sessions go, or come back.

A chat goes and comes back with its helpers, and each is named by itself, so
whoever keeps something of a session needs to know nothing of helpers.
"""

from collections.abc import Sequence

from lamplighter.core.chat_helpers import SavedSession
from lamplighter.core.deleted_use import spent_by, spent_payload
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


def sessions_deleted(sessions: Sequence[SavedSession], at: str) -> ServiceEvents:
    """Say that sessions were deleted, with how much each held and had spent.

    It never holds a name or a word of a session.
    """
    return _saved(
        SESSION_DELETED,
        [
            {
                "session": each.session_id,
                "events": len(each.events),
                "spent": [*spent_payload(spent_by(each.events))],
            }
            for each in sessions
        ],
        at,
    )


def sessions_brought_back(session_ids: Sequence[str], at: str) -> ServiceEvents:
    """Say that deleted sessions are back, each with every event it held."""
    return _saved(SESSION_BROUGHT_BACK, [{"session": each} for each in session_ids], at)


def sessions_emptied(session_ids: Sequence[str], at: str) -> ServiceEvents | None:
    """Say of each deleted session that nothing is left of it. None for no session."""
    if not session_ids:
        return None
    return _saved(SESSION_EMPTIED, [{"session": each} for each in session_ids], at)


def _saved(kind: str, payloads: Sequence[JsonObject], at: str) -> ServiceEvents:
    events = tuple(
        NewEvent(type=kind, v=READ_VERSION[kind], payload=payload, at=at)
        for payload in payloads
    )
    return ServiceEvents(service_session_started(at), events)
