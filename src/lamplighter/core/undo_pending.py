"""Finds the undo of a session that was saved and not yet carried out to its end."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, cast

from lamplighter.core.event_types import EFFECTS_UNDONE, UNDO_PLANNED
from lamplighter.ports import BlobHandle, Event, from_stored


@dataclass(frozen=True, slots=True)
class PendingUndo:
    """An `undo_planned` that no `effects_undone` names yet.

    `planned_seq` is the seq of its `undo_planned`, `plan` the handle of
    the saved plan, and `plan_hash` the hash your yes was bound to.
    """

    planned_seq: int
    plan: BlobHandle
    plan_hash: str


def pending_undo(events: Sequence[Event]) -> PendingUndo | None:
    """Give the session's pending undo, or None.

    An undo is saved only while none is pending, so the `effects_undone`
    that follows an `undo_planned` is that undo's own. Raises ValueError for
    a payload that does not fit its type.
    """
    pending: PendingUndo | None = None
    for event in events:
        if event.type == UNDO_PLANNED:
            pending = _planned(event)
        elif event.type == EFFECTS_UNDONE:
            pending = None
    return pending


def _planned(event: Event) -> PendingUndo:
    plan, plan_hash = event.payload.get("plan"), event.payload.get("plan_hash")
    if not isinstance(plan, dict) or not isinstance(plan_hash, str):
        raise ValueError("undo_planned names its plan and the plan's hash")
    handle = from_stored(BlobHandle, cast(dict[str, Any], plan))
    return PendingUndo(planned_seq=event.seq, plan=handle, plan_hash=plan_hash)
