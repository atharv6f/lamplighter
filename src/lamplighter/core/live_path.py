"""A session's events without the parts that a changed message replaced. Pure.

You can change a message you sent earlier and send it again. The new
message starts a run of its own at the end of the log, and names the
message it replaces. Nothing is deleted: the old message, its answer and
all that followed stay in the log, for their costs, their undo and for you
to read. The model is shown the live path only, so its next request reads
as if the replaced part had never been said.
"""

from collections.abc import Sequence

from lamplighter.core.event_types import MEMORY_SNAPSHOT
from lamplighter.ports import RUN_STARTED, USER_MESSAGE, Event


def live_path(events: Sequence[Event]) -> list[Event]:
    """Give the events the session goes on from, in order.

    `events` are the session's own, from its first. A message that replaces
    another takes out all from the start of the run the other started up to
    the start of its own. A part once taken out stays out, so a message
    changed twice leaves only its newest version.

    Raises ValueError for a message that replaces none on the path, since
    such a message is refused before it is saved.
    """
    path = list(events)
    for event in events:
        if event.type == USER_MESSAGE and event.payload.get("replaces") is not None:
            path = _without_replaced(path, event)
    return path


def _without_replaced(path: Sequence[Event], message: Event) -> list[Event]:
    replaced = message.payload.get("replaces")
    earlier = (e for e in path if e.type == USER_MESSAGE and e.seq < message.seq)
    old = next((e for e in earlier if e.event_id == replaced), None)
    if old is None:
        raise ValueError("a message replaces none on the session's live path")
    first, start = _run_start(path, old), _run_start(path, message)
    # A memory index is saved once for the whole session, by the run that
    # first needs it, so it outlives that run.
    return [
        event
        for event in path
        if not first <= event.seq < start or event.type == MEMORY_SNAPSHOT
    ]


def _run_start(path: Sequence[Event], message: Event) -> int:
    for event in path:
        if event.type == RUN_STARTED and event.run_id == message.run_id:
            return event.seq
    raise ValueError("a message is in a run that never started")
