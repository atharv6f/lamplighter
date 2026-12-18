"""The events that name a session and file it in a folder.

Both are a `session_named` in the session's side log. Each names only the
key it changes, so a rename leaves the folder as it was and a filing
leaves the name: a key that is absent was not touched, and a null one
takes the name or the folder away.
"""

from lamplighter.core.event_types import READ_VERSION, SESSION_NAMED
from lamplighter.ports import NewEvent
from lamplighter.ports.json_value import JsonObject


def renamed_event(session_id: str, name: str | None, at: str) -> NewEvent:
    """Give the event that names a session, or takes its name away when None."""
    return _named({"session": session_id, "name": name}, at)


def filed_event(session_id: str, folder: str | None, at: str) -> NewEvent:
    """Give the event that files a session in a folder, or takes it out when None."""
    return _named({"session": session_id, "folder": folder}, at)


def _named(payload: JsonObject, at: str) -> NewEvent:
    return NewEvent(SESSION_NAMED, READ_VERSION[SESSION_NAMED], payload, at)
