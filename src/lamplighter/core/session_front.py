"""The front of a session's prompts: the run's front, with the session's memory index.

Pure. The index is the one saved at the session's first run, so the front
is the same at every step of the session, whatever is saved to memory
during it. Turning Private on or off gives the next run the other index.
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
    index = index_of_newest_run(events)
    if index is None:
        return front
    text = index.payload.get("text")
    if not isinstance(text, str):
        raise ValueError("a memory_snapshot has no text")
    if not text:
        return front
    return dataclasses.replace(front, system=(*front.system, text))
