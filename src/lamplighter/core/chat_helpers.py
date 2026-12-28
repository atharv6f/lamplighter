"""The helpers of a chat, which are deleted, brought back and emptied with it."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import TOOL_INTENT
from lamplighter.core.open_helpers import helper_started
from lamplighter.core.session_roots import parent_of
from lamplighter.ports import Event, EventLog, Failure


@dataclass(frozen=True, slots=True)
class SavedSession:
    """A session in the log, and how many events its own stream holds."""

    session_id: str
    events: int


async def helpers_of(
    log: EventLog, session_id: str
) -> tuple[SavedSession, ...] | Failure:
    """Give every helper the session started, and every one those started."""
    read = await with_helpers(log, session_id)
    if isinstance(read, Failure):
        return read
    return tuple(
        SavedSession(each, len(events))
        for each, events in read.items()
        if each != session_id
    )


async def with_helpers(
    log: EventLog, session_id: str
) -> dict[str, Sequence[Event]] | Failure:
    """Give the events of the session, and of each helper at work for it.

    A run made again from a step copies the calls before it, so its session
    names helpers another chat started. Only a helper whose own first event
    names the session as its parent is one of its helpers.
    """
    own = await log.read(session_id, 0)
    if isinstance(own, Failure):
        return own
    read: dict[str, Sequence[Event]] = {session_id: own}
    waiting = [session_id]
    while waiting:
        parent = waiting.pop()
        started = [
            helper_started(each) for each in read[parent] if each.type == TOOL_INTENT
        ]
        for helper in dict.fromkeys(filter(None, started)):
            events = await log.read(helper, 0)
            if isinstance(events, Failure):
                return events
            # One deleted by itself has no event left.
            if events and parent_of(events[0].payload) == parent:
                read[helper] = events
                waiting.append(helper)
    return read
