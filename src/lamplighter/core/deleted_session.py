"""What the service's own session saves when a session is deleted."""

from collections.abc import Iterable

from lamplighter.core.event_types import READ_VERSION, SESSION_DELETED, SESSION_STARTED
from lamplighter.core.harness_texts import session_deleted
from lamplighter.ports import (
    Event,
    NewEvent,
    Outbound,
    deleted_notice_id,
    notice_out_id,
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


def deleted_notice(session_id: str, exported_to: str) -> Outbound:
    """Give the Mac's row of the notice that a session was deleted.

    Its out id comes from the session's id and the export's folder, as
    `deleted_notice_id` says. Its place is the Mac, so the app's receipt
    marks it, as it marks any other notice.
    """
    return Outbound(
        out_id=notice_out_id(deleted_notice_id(session_id, exported_to)),
        session_id=service_session_id(),
        kind="notice",
        text=session_deleted(exported_to),
        place="mac",
    )


def deleted_event(session_id: str, events: int, exported_to: str, at: str) -> NewEvent:
    """Give the `session_deleted` event: the session, its count and its export.

    It never holds a name or a word of the session. It is its own notice,
    so it names the notice's row.
    """
    return NewEvent(
        type=SESSION_DELETED,
        v=READ_VERSION[SESSION_DELETED],
        payload={
            "session": session_id,
            "events": events,
            "exported_to": exported_to,
            "out_id": deleted_notice(session_id, exported_to).out_id,
        },
        at=at,
    )


def is_deleted_in(events: Iterable[Event], session_id: str) -> bool:
    """Say whether the service's own events say that the session was deleted."""
    return any(
        event.type == SESSION_DELETED and event.payload.get("session") == session_id
        for event in events
    )
