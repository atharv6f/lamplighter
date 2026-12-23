"""The front of a session's prompts: the run's front, with the session's memory index.

Pure. The index is the one saved at the session's first run, so the front
is the same at every step of the session that one model answers, whatever
is saved to memory during it. Turning Private on or off gives the next run
the other index.
"""

import dataclasses
from collections.abc import Sequence

from lamplighter.core.memory_snapshot import index_of_newest_run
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
    index = index_of_newest_run(events)
    if index is None:
        return ""
    text = index.payload.get("text")
    if not isinstance(text, str):
        raise ValueError("a memory_snapshot has no text")
    return text
