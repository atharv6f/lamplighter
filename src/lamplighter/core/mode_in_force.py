"""A session's permission mode in force, read from its own two streams.

One rule, wherever the mode is read: the `to` of the newest `mode_changed`
in the session's side log, else the `mode` its `session_started` saved,
else `auto`, for a session from before modes. So a session's mode never
depends on a setting that changes later, and a replay of its streams
gives each run the mode it ran under.
"""

from collections.abc import Sequence
from typing import Literal

from lamplighter.core.event_types import MODE_CHANGED, READ_VERSION, SESSION_STARTED
from lamplighter.ports import Event, NewEvent
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import PERMISSION_MODE_VALUES, PermissionMode

# Who changes a mode: you, you through the helper's parent, or the harness, as
# a run of yours, or of the job after yours, starts in a job's session.
type ChangedBy = Literal["you", "parent", "harness"]
_CHANGED_BY: tuple[ChangedBy, ...] = ("you", "parent", "harness")

# How much each mode lets a session do with nobody asked: read only lets
# no change through, ask lets one through after a yes, and auto lets the
# owner's rules decide alone.
_POWER: dict[PermissionMode, int] = {"read_only": 0, "ask": 1, "auto": 2}


def mode_in_force(
    session_id: str, session_events: Sequence[Event], side_events: Sequence[Event]
) -> PermissionMode:
    """Give the session's mode from its own events and its side log's events.

    A `mode_changed` that `mode_change` does not read is passed over, as
    the fold passes it over. A first event whose mode is none a session can
    have gives `auto` here; the fold shows no such session at all.
    """
    return in_force(_changed(session_id, side_events), started_mode(session_events))


def mode_change(payload: JsonObject, session_id: str) -> PermissionMode | None:
    """Give the mode a `mode_changed` of this session sets, or None if it is not one.

    It is one only when it names the session, its changer is you, the
    helper's parent or the harness, and its `to` and its `was` (null for a
    first mode) are modes a session can have.
    """
    if payload.get("session") != session_id or payload.get("by") not in _CHANGED_BY:
        return None
    was = payload.get("was")
    if was is not None and as_mode(was) is None:
        return None
    return as_mode(payload.get("to"))


def mode_changed(
    session_id: str,
    was: PermissionMode | None,
    to: PermissionMode,
    client: str,
    at: str,
    *,
    by: ChangedBy = "you",
) -> NewEvent:
    """Give the change of a session's mode for its side log. `was` is None at first."""
    payload: JsonObject = {
        "session": session_id,
        "to": to,
        "was": was,
        "by": by,
        "client": client,
    }
    return NewEvent(MODE_CHANGED, READ_VERSION[MODE_CHANGED], payload, at)


def in_force(
    changed: PermissionMode | None, started: PermissionMode | None
) -> PermissionMode:
    """Give the newest change, else the mode the session started in, else `auto`."""
    return changed or started or "auto"


def newest_change(session_id: str, side_events: Sequence[Event]) -> JsonObject | None:
    """Give the payload of the session's newest change of mode, or None for none."""
    for event in reversed(side_events):
        if event.type != MODE_CHANGED:
            continue
        if mode_change(event.payload, session_id) is not None:
            return event.payload
    return None


def _changed(session_id: str, side_events: Sequence[Event]) -> PermissionMode | None:
    newest = newest_change(session_id, side_events)
    return None if newest is None else mode_change(newest, session_id)


def started_mode(session_events: Sequence[Event]) -> PermissionMode | None:
    """Give the mode the session's first event saved, or None when it saved none."""
    if not session_events or session_events[0].type != SESSION_STARTED:
        return None
    return as_mode(session_events[0].payload.get("mode"))


def as_mode(value: object) -> PermissionMode | None:
    """Give the value as a mode, or None when it is none a session can have."""
    for mode in PERMISSION_MODE_VALUES:
        if value == mode:
            return mode
    return None


def looser(after: PermissionMode, before: PermissionMode) -> bool:
    """Say whether a move from `before` to `after` gives the session more power."""
    return _POWER[after] > _POWER[before]


def strictest(modes: Sequence[PermissionMode]) -> PermissionMode:
    """Give the mode of the list that lets the fewest changes through."""
    return min(modes, key=_POWER.__getitem__)


def auto_mode() -> PermissionMode:
    """Give `auto`, the default mode where no owner file sets one."""
    return "auto"
