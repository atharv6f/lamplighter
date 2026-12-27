"""The helpers of a chat, which are deleted, brought back and emptied with it."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import TOOL_INTENT
from lamplighter.core.open_helpers import helper_started
from lamplighter.core.session_roots import parent_of
from lamplighter.ports import Event, EventLog, Failure


@dataclass(frozen=True, slots=True)
class SavedSession:
    """A session in the log, and the events of its own stream."""

    session_id: str
    events: Sequence[Event]


async def helpers_of(
    log: EventLog, session_id: str
) -> tuple[SavedSession, ...] | Failure:
    """Give every helper the session started, and every one those started.

    A run made again from a step copies the calls before it, so its session
    names helpers another chat started. Only a helper whose own first event
    names the session as its parent is one of its helpers.
    """
    found: list[SavedSession] = []
    waiting = [session_id]
    while waiting:
        parent = waiting.pop()
        events = await log.read(parent, 0)
        if isinstance(events, Failure):
            return events
        started = [helper_started(each) for each in events if each.type == TOOL_INTENT]
        for helper in dict.fromkeys(filter(None, started)):
            own = await log.read(helper, 0)
            if isinstance(own, Failure):
                return own
            # One deleted by itself has no event left.
            if own and parent_of(own[0].payload) == parent:
                found.append(SavedSession(helper, own))
                waiting.append(helper)
    return tuple(found)
