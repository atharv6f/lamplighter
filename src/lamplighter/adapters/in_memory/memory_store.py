"""A memory store kept in memory, for tests. It refuses what the file store does.

Its ranking is its own and is not BM25, so no test can pass by assuming
one adapter's ranking: it counts the distinct words of the query a fact
holds, then sorts by id.
"""

import re

from lamplighter.ports import (
    ChangedBy,
    Failure,
    FailureKind,
    MemoryItem,
    StoredItems,
    ThingChange,
    by_problem,
    change_problem,
    fact_change,
    in_use_items,
    item_problem,
    with_change,
)

_SOURCE = "MemoryStore/in_memory"
_NOT_WORD = re.compile(r"\W+")


class InMemoryMemoryStore:
    """Keeps every item in a dict by its id. Satisfies MemoryStore."""

    def __init__(self) -> None:
        self.by_id: dict[str, MemoryItem] = {}
        self._changes: dict[str, tuple[ThingChange, ...]] = {}

    async def put(self, item: MemoryItem, by: ChangedBy) -> None | Failure:
        """Save a new item, or change nothing when the same item is saved already."""
        problem = item_problem(item) or by_problem(by)
        if problem is not None:
            return _refused("invalid_input", f"This item cannot be saved: {problem}.")
        saved = self.by_id.get(item.id)
        if saved is None:
            self._save(None, item, by)
            return None
        if saved == item:
            return None
        return _refused(
            "conflict", f"An item with the id {item.id} holds other fields."
        )

    async def change(
        self, before: MemoryItem, after: MemoryItem, by: ChangedBy
    ) -> None | Failure:
        """Replace the saved item with `after`, only when it is still `before`."""
        refused = change_problem(before, after) or by_problem(by)
        if refused is not None:
            return _refused("invalid_input", refused)
        saved = self.by_id.get(after.id)
        if saved == after:
            return None
        if saved != before:
            return _refused(
                "conflict", f"The item {after.id} changed since it was read."
            )
        self._save(before, after, by)
        return None

    async def get(self, item_id: str) -> MemoryItem | Failure:
        """Give the saved item with this id, whatever its status."""
        saved = self.by_id.get(item_id)
        if saved is None:
            return _refused("invalid_input", f"No item has the id {item_id}.")
        return saved

    async def changes(self, item_id: str) -> tuple[ThingChange, ...] | Failure:
        """Give what changed of the saved item and by whom, oldest first."""
        if item_id not in self.by_id:
            return _refused("invalid_input", f"No item has the id {item_id}.")
        return self._changes.get(item_id, ())

    async def items(self) -> StoredItems | Failure:
        """Give every item, sorted by id. This store never fails to read one."""
        return StoredItems(tuple(self.by_id[key] for key in sorted(self.by_id)), ())

    async def recall(
        self, query: str, k: int, kept_here: bool
    ) -> tuple[MemoryItem, ...] | Failure:
        """Give at most `k` items in use, most query words held first, then by id."""
        wanted = _words(query)
        counted: list[tuple[int, str, MemoryItem]] = []
        for item in in_use_items(tuple(self.by_id.values()), kept_here):
            held = len(wanted & _words(item.text))
            if held:
                counted.append((-held, item.id, item))
        counted.sort(key=lambda entry: (entry[0], entry[1]))
        return tuple(item for _, _, item in counted[: max(k, 0)])

    def _save(
        self, before: MemoryItem | None, after: MemoryItem, by: ChangedBy
    ) -> None:
        self.by_id[after.id] = after
        self._changes[after.id] = with_change(
            self._changes.get(after.id, ()), fact_change(before, after, by)
        )


def _words(text: str) -> set[str]:
    return {word for word in _NOT_WORD.split(text.casefold()) if word}


def _refused(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=_SOURCE)
