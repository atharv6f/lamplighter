"""A session's events without the parts that a changed message replaced. Pure.

You can change a message you sent earlier and send it again. The new
message starts a run of its own at the end of the log, and names the
message it replaces. Nothing is deleted: the old message, its answer and
all that followed stay in the log, for their costs, their undo and for you
to read. The model is shown the live path only, so its next request reads
as if the replaced part had never been said.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import MEMORY_SNAPSHOT
from lamplighter.core.user_message import is_outside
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


def path_without(events: Sequence[Event], replaced: str | None) -> list[Event]:
    """Give the live path as it is once a message replaces the one with this id.

    With None, nothing is replaced. The new message is not saved yet, so the
    path ends before the run the old one started.
    """
    path = live_path(events)
    old = next(
        (e for e in path if e.type == USER_MESSAGE and e.event_id == replaced), None
    )
    if old is None:
        return path
    start = _run_start(path, old)
    return [event for event in path if event.seq < start]


@dataclass(frozen=True, slots=True)
class Replaceable:
    """A message that a changed one may replace, as its log saved it.

    `on_this_mac` says its run was asked to use only the model on this Mac.
    """

    message: Event
    on_this_mac: bool


def replaceable(events: Sequence[Event], message_id: str) -> Replaceable | None:
    """Give the message with this id, or None when no changed one may replace it.

    It must be your own words, be the first message of its run, and be on
    the live path. One that joined a run that was already going is left out,
    since the run began without it. So is one with a job's run after it,
    whose result would go with it, and a review's first message, which
    you didn't type.
    """
    path = live_path(events)
    message = next(
        (e for e in path if e.type == USER_MESSAGE and e.event_id == message_id), None
    )
    if message is None or is_outside(message.payload):
        return None
    in_run = [event for event in path if event.run_id == message.run_id]
    if next(e for e in in_run if e.type == USER_MESSAGE) != message:
        return None
    started = next(event for event in in_run if event.type == RUN_STARTED)
    since = [e for e in path if e.type == RUN_STARTED and e.seq >= started.seq]
    if any(event.payload.get("trigger") != "message" for event in since):
        return None
    asked = started.payload.get("asked")
    if isinstance(asked, dict) and asked.get("review") is not None:
        return None
    return Replaceable(message, started.payload.get("on_this_mac") is True)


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
