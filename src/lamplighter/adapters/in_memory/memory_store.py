"""A memory store kept in memory, for tests. It refuses what the file store does.

Its ranking is its own and is not BM25, so no test can pass by assuming
one adapter's ranking: it counts the distinct words of the query a fact
holds, then sorts by id.
"""

import re

from lamplighter.ports import (
    Failure,
    FailureKind,
    MemoryItem,
    StoredItems,
    in_use,
    item_problem,
)

_SOURCE = "MemoryStore/in_memory"
_NOT_WORD = re.compile(r"\W+")


class InMemoryMemoryStore:
    """Keeps every item in a dict by its id. Satisfies MemoryStore."""

    def __init__(self) -> None:
        self.by_id: dict[str, MemoryItem] = {}

    async def put(self, item: MemoryItem) -> None | Failure:
        """Save a new item, or change nothing when the same item is saved already."""
        problem = item_problem(item)
        if problem is not None:
            return _refused("invalid_input", f"This item cannot be saved: {problem}.")
        saved = self.by_id.get(item.id)
        if saved is None:
            self.by_id[item.id] = item
            return None
        if saved == item:
            return None
        return _refused(
            "conflict", f"An item with the id {item.id} holds other fields."
        )

    async def change(self, before: MemoryItem, after: MemoryItem) -> None | Failure:
        """Replace the saved item with `after`, only when it is still `before`."""
        if before.id != after.id:
            return _refused("invalid_input", "A change keeps the item's id.")
        problem = item_problem(after)
        if problem is not None:
            return _refused("invalid_input", f"This item cannot be saved: {problem}.")
        saved = self.by_id.get(after.id)
        if saved == after:
            return None
        if saved != before:
            return _refused(
                "conflict", f"The item {after.id} changed since it was read."
            )
        self.by_id[after.id] = after
        return None

    async def get(self, item_id: str) -> MemoryItem | Failure:
        """Give the saved item with this id, whatever its status."""
        saved = self.by_id.get(item_id)
        if saved is None:
            return _refused("invalid_input", f"No item has the id {item_id}.")
        return saved

    async def items(self) -> StoredItems | Failure:
        """Give every item, sorted by id. This store never fails to read one."""
        return StoredItems(tuple(self.by_id[key] for key in sorted(self.by_id)), ())

    async def recall(
        self, query: str, k: int, private: bool
    ) -> tuple[MemoryItem, ...] | Failure:
        """Give at most `k` items in use, most query words held first, then by id."""
        wanted = _words(query)
        stored = tuple(self.by_id.values())
        counted: list[tuple[int, str, MemoryItem]] = []
        for item in stored:
            if not in_use(item, stored, private):
                continue
            held = len(wanted & _words(item.text))
            if held:
                counted.append((-held, item.id, item))
        counted.sort(key=lambda entry: (entry[0], entry[1]))
        return tuple(item for _, _, item in counted[:k])


def _words(text: str) -> set[str]:
    return {word for word in _NOT_WORD.split(text.casefold()) if word}


def _refused(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=_SOURCE)
