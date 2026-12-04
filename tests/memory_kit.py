"""Made-up memory items for tests, about a made-up owner called Sam."""

import asyncio
import dataclasses
from collections.abc import Coroutine
from typing import Any

from lamplighter.ports import Failure, MemoryItem, MemoryStatus, StoredItems

AT = "2026-11-28T10:04:12.311Z"
LATER = "2026-11-29T08:15:40.020Z"


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def item(
    item_id: str = "m-3f2a9c1e5b7d",
    text: str = "Sam is vegetarian and does not eat fish.",
    status: MemoryStatus = "active",
    **fields: Any,
) -> MemoryItem:
    """Give an item made by a `remember` call, with any field changed by name."""
    made = MemoryItem(
        v=1,
        id=item_id,
        type="user",
        status=status,
        text=text,
        source="you",
        via="remember",
        tainted=False,
        private=False,
        session_id="s-7c1e",
        reply_seq=41,
        call_index=0,
        quote="I don't eat fish either, by the way",
        replaces=None,
        replaced_by=None,
        created_at=AT,
        confirmed_at=AT,
        changed_at=AT,
        reason="your_words",
    )
    return dataclasses.replace(made, **fields)


def by_command(item_id: str, text: str, **fields: Any) -> MemoryItem:
    """Give an item that `memory add` saved: no session, no quote."""
    made = item(
        item_id,
        text,
        via="command",
        session_id=None,
        reply_seq=None,
        call_index=None,
        quote=None,
        reason="command",
    )
    return dataclasses.replace(made, **fields)


def stored(result: StoredItems | Failure) -> StoredItems:
    assert isinstance(result, StoredItems), result
    return result


def got(result: MemoryItem | Failure) -> MemoryItem:
    assert isinstance(result, MemoryItem), result
    return result


def failed(result: object) -> Failure:
    assert isinstance(result, Failure), f"expected a failure, got {result!r}"
    return result


def found(result: tuple[MemoryItem, ...] | Failure) -> tuple[str, ...]:
    assert not isinstance(result, Failure), result
    return tuple(each.id for each in result)
