"""The permission mode a call is decided under, which a helper's parents can tighten.

A helper's mode is its own: its parent's when it started, then each change
you made to the parent, which is saved in the helper's side log too. A
change of the parent's mode finds the helpers at work in the parent's log
before it is saved, so a helper that starts between that read and the save
keeps the mode it started in. Taking the strictest of the helper's mode and
every parent's above it closes that gap: a mode you tighten reaches a
helper at its next call, whenever the helper started.
"""

from collections.abc import Sequence

from lamplighter.core.event_types import SESSION_STARTED
from lamplighter.core.mode_in_force import mode_in_force, strictest
from lamplighter.ports import Event, EventLog, Failure, side_log_id
from lamplighter.ports.owner_records import PermissionMode


async def decision_mode(
    session_id: str, events: Sequence[Event], log: EventLog
) -> PermissionMode | Failure:
    """Give the strictest of the session's mode in force and each parent's.

    `events` are the session's own, as the run read them this pass. A
    session with no parent gives its own mode. Each parent's whole log is
    read at each call of a helper, which the log's one read allows: its
    first event and its side log are all the mode needs.
    """
    side = await log.read(side_log_id(session_id), 0)
    if isinstance(side, Failure):
        return side
    modes: list[PermissionMode] = [mode_in_force(session_id, events, side)]
    parent = _parent(events)
    while parent is not None:
        own = await log.read(parent, 0)
        if isinstance(own, Failure):
            return own
        side = await log.read(side_log_id(parent), 0)
        if isinstance(side, Failure):
            return side
        modes.append(mode_in_force(parent, own, side))
        parent = _parent(own)
    return strictest(modes)


def _parent(events: Sequence[Event]) -> str | None:
    # A helper's first event names the call that started it, and so its
    # parent's session. A chain of helpers ends at a session with none.
    if not events or events[0].type != SESSION_STARTED:
        return None
    origin = events[0].payload.get("parent")
    if not isinstance(origin, dict):
        return None
    parent = origin.get("session_id")
    return parent if isinstance(parent, str) else None
