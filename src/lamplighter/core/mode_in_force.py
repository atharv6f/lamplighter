"""A session's permission mode in force, read from its own two streams.

One rule, wherever the mode is read: the `to` of the newest `mode_changed`
in the session's side log, else the `mode` its `session_started` saved,
else `auto`, for a session from before modes. So a session's mode never
depends on a setting that changes later, and a replay of its streams
gives each run the mode it ran under.
"""

from collections.abc import Sequence

from lamplighter.core.event_types import MODE_CHANGED, SESSION_STARTED
from lamplighter.ports import Event
from lamplighter.ports.owner_records import PERMISSION_MODE_VALUES, PermissionMode

# Who changes a mode: you, or you through the helper's parent.
_CHANGED_BY = ("you", "parent")


def mode_in_force(
    session_id: str, session_events: Sequence[Event], side_events: Sequence[Event]
) -> PermissionMode:
    """Give the session's mode from its own events and its side log's events.

    A `mode_changed` that names another session, or a mode or a changer no
    change can have, is not read: the fold leaves it out too.
    """
    return in_force(_changed(session_id, side_events), _started(session_events))


def in_force(
    changed: PermissionMode | None, started: PermissionMode | None
) -> PermissionMode:
    """Give the newest change, else the mode the session started in, else `auto`."""
    return changed or started or "auto"


def _changed(session_id: str, side_events: Sequence[Event]) -> PermissionMode | None:
    for event in reversed(side_events):
        payload = event.payload
        if event.type != MODE_CHANGED or payload.get("session") != session_id:
            continue
        if payload.get("by") not in _CHANGED_BY:
            continue
        found = _mode(payload.get("to"))
        if found is not None:
            return found
    return None


def _started(session_events: Sequence[Event]) -> PermissionMode | None:
    if not session_events or session_events[0].type != SESSION_STARTED:
        return None
    return _mode(session_events[0].payload.get("mode"))


def _mode(value: object) -> PermissionMode | None:
    for mode in PERMISSION_MODE_VALUES:
        if value == mode:
            return mode
    return None
