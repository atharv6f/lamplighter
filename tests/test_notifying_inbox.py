"""The inbox the owner link's signal hub hears: it tells only of changes it saved."""

import asyncio
import dataclasses

from lamplighter.adapters import NotifyingInbox
from lamplighter.adapters.in_memory import InMemoryInbox
from lamplighter.ports import Accepted, Failure
from tests.store_samples import inbound

# The in-memory inbox refuses a row over this many bytes.
_LIMIT = 10_000


def test_a_new_row_and_a_routed_one_are_each_told_once() -> None:
    told: list[int] = []
    inbox = NotifyingInbox(InMemoryInbox(_LIMIT), lambda: told.append(len(told)))

    async def calls() -> None:
        first = await inbox.accept(inbound())
        assert isinstance(first, Accepted), first
        assert told == [0]
        assert await inbox.mark_routed(first.inbox_id, "sess-a", 4) is None
        assert told == [0, 1]

    asyncio.run(calls())


def test_a_second_copy_and_a_refused_call_are_never_told() -> None:
    told: list[int] = []
    inbox = NotifyingInbox(InMemoryInbox(_LIMIT), lambda: told.append(len(told)))

    async def calls() -> list[object]:
        first = await inbox.accept(inbound())
        assert isinstance(first, Accepted), first
        told.clear()
        return [
            await inbox.accept(inbound()),
            await inbox.accept(dataclasses.replace(inbound("n2"), text="x" * _LIMIT)),
            await inbox.mark_routed(99, "sess-a", 1),
            await inbox.pending(),
            await inbox.session_of("telegram", "n1"),
        ]

    again, too_large, unknown, _, _ = asyncio.run(calls())
    assert isinstance(again, Accepted) and not again.is_new
    assert isinstance(too_large, Failure) and too_large.kind == "too_large"
    assert isinstance(unknown, Failure) and unknown.kind == "invalid_input"
    assert told == []
