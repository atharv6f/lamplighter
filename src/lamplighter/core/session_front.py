"""The front of a session's prompts: the run's front, with the session's memory index.

Pure. The index is read from the session's first `memory_snapshot`, so
the front is the same at every step of the session, whatever is saved to
memory during it.
"""

import dataclasses
from collections.abc import Sequence

from lamplighter.core.event_types import MEMORY_SNAPSHOT
from lamplighter.core.prompt_front import Front
from lamplighter.ports import Event


def session_front(front: Front, events: Sequence[Event]) -> Front:
    """Give `front` with the session's memory index as its last system text.

    A session with no snapshot, or whose snapshot has an empty text, gets
    `front` as it is.
    """
    text = _index_of(events)
    if not text:
        return front
    return dataclasses.replace(front, system=(*front.system, text))


def shared_texts(front: Front, events: Sequence[Event]) -> int:
    """Give how many system texts of a session's `front` every session has.

    They are all but the memory index, which is the session's own.
    """
    index = _index_of(events)
    has_index = bool(index) and front.system[-1:] == (index,)
    return len(front.system) - has_index


def _index_of(events: Sequence[Event]) -> str:
    first = next((event for event in events if event.type == MEMORY_SNAPSHOT), None)
    if first is None:
        return ""
    text = first.payload.get("text")
    if not isinstance(text, str):
        raise ValueError("a memory_snapshot has no text")
    return text
