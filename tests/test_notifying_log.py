"""The log the owner link's feed waits on: it tells only of batches it saved."""

import asyncio

from lamplighter.adapters import NotifyingLog
from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.ports import Failure, NewEvent

AT = "2026-12-01T09:00:00.000Z"


def _note(text: str) -> NewEvent:
    return NewEvent(type="note", v=1, payload={"text": text}, at=AT)


def test_each_saved_batch_is_told_once_and_a_refused_one_never() -> None:
    told: list[int] = []
    log = NotifyingLog(InMemoryEventLog({}, 10_000), lambda: told.append(len(told)))

    async def appends() -> list[object]:
        return [
            await log.append("made-up", [_note("one"), _note("two")], 0),
            # The session's last seq is 2, so this append is refused.
            await log.append("made-up", [_note("three")], 0),
            await log.append("made-up", [_note("three")], 2),
        ]

    first, refused, last = asyncio.run(appends())
    assert (first, last) == (2, 3)
    assert isinstance(refused, Failure)
    assert told == [0, 1]
