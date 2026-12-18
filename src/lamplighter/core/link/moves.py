"""The event that moves where a session's replies and questions go."""

from typing import Literal

from lamplighter.core.event_types import READ_VERSION, SESSION_MOVED
from lamplighter.ports import NewEvent
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import Place

# Who moved a session: you, or the phone's unpairing, which moves every
# session that sent to the phone back to the Mac.
type MovedBy = Literal["you", "unpaired"]


def session_moved_event(
    session_id: str, to: Place, was: Place, by: MovedBy, at: str
) -> NewEvent:
    """Give the `session_moved` that sends a session's replies to `to` from now on.

    It is saved in the session's side log. `was` is the place it sent to
    before the move.
    """
    payload: JsonObject = {"session": session_id, "to": to, "was": was, "by": by}
    return NewEvent(SESSION_MOVED, READ_VERSION[SESSION_MOVED], payload, at)
