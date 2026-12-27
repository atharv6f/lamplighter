"""Reads every run of a chat, those of its helpers included."""

from collections.abc import Sequence

from lamplighter.core.event_types import TOOL_INTENT
from lamplighter.ports import Event, EventLog, Failure


async def runs_of_chat(log: EventLog, chat_id: str) -> list[list[Event]] | Failure:
    """Give the events of each run of the chat and of the helpers it started.

    A helper is a session of its own, and may start helpers too. A session
    that is not in the log gives no run.
    """
    runs: list[list[Event]] = []
    waiting = [chat_id]
    while waiting:
        events = await log.read(waiting.pop(), 0)
        if isinstance(events, Failure):
            return events
        runs.extend(_runs_in(events))
        waiting.extend(_helpers_started(events))
    return runs


def _runs_in(events: Sequence[Event]) -> list[list[Event]]:
    runs: dict[str, list[Event]] = {}
    for event in events:
        if event.run_id is not None:
            runs.setdefault(event.run_id, []).append(event)
    return list(runs.values())


def _helpers_started(events: Sequence[Event]) -> list[str]:
    # The id is read and not worked out again from the call's place: a run
    # made again from a step has fewer events than the helper's id counted.
    briefs = [
        event.payload.get("sub_run") for event in events if event.type == TOOL_INTENT
    ]
    return [str(brief["child"]) for brief in briefs if isinstance(brief, dict)]
