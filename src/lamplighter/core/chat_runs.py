"""Reads every run of a chat, those of its helpers included."""

from collections.abc import Sequence

from lamplighter.core.chat_helpers import with_helpers
from lamplighter.ports import Event, EventLog, Failure


async def runs_of_chat(log: EventLog, chat_id: str) -> list[list[Event]] | Failure:
    """Give the events of each run of the chat and of its helpers.

    A session that is not in the log gives no run.
    """
    read = await with_helpers(log, chat_id)
    if isinstance(read, Failure):
        return read
    return [run for events in read.values() for run in _runs_in(events)]


def _runs_in(events: Sequence[Event]) -> list[list[Event]]:
    runs: dict[str, list[Event]] = {}
    for event in events:
        if event.run_id is not None:
            runs.setdefault(event.run_id, []).append(event)
    return list(runs.values())
