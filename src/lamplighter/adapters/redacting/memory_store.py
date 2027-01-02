"""A memory store that refuses to save a fact holding a secret in use."""

from lamplighter.adapters.redacting.changed_by import scrubbed_by
from lamplighter.adapters.redacting.forms import Redaction
from lamplighter.ports import (
    ChangedBy,
    Failure,
    MemoryItem,
    MemoryStore,
    StoredItems,
    ThingChange,
)

_STORE = "memory"


class RedactingMemoryStore:
    """Refuses a write whose text or quote holds a secret. Satisfies MemoryStore.

    A placeholder in a memory would be a wrong fact, so a hit refuses the
    write instead of scrubbing it, as an undo copy is refused. A change
    that keeps the text and the quote passes unscanned, so an item whose
    text holds a secret added to the secret store later can still be
    forgotten. The name of the client that made a change is no fact, so it
    is scrubbed.
    """

    def __init__(self, inner: MemoryStore, redaction: Redaction) -> None:
        """Save into `inner`, refusing what holds a form of `redaction`."""
        self._inner = inner
        self._redaction = redaction

    async def put(self, item: MemoryItem, by: ChangedBy) -> None | Failure:
        """Save the item, or give `invalid_input` when its words hold a secret."""
        if self._holds_secret(item):
            return _refused()
        return await self._inner.put(item, scrubbed_by(self._redaction, _STORE, by))

    async def change(
        self, before: MemoryItem, after: MemoryItem, by: ChangedBy
    ) -> None | Failure:
        """Change the item, scanning only words that change."""
        same_words = (after.text, after.quote) == (before.text, before.quote)
        if not same_words and self._holds_secret(after):
            return _refused()
        by = scrubbed_by(self._redaction, _STORE, by)
        return await self._inner.change(before, after, by)

    async def get(self, item_id: str) -> MemoryItem | Failure:
        """Give what `inner` gives."""
        return await self._inner.get(item_id)

    async def changes(self, item_id: str) -> tuple[ThingChange, ...] | Failure:
        """Give what `inner` gives: a list of changes never holds a fact's words."""
        return await self._inner.changes(item_id)

    async def items(self) -> StoredItems | Failure:
        """Give what `inner` gives."""
        return await self._inner.items()

    async def recall(
        self, query: str, k: int, kept_here: bool
    ) -> tuple[MemoryItem, ...] | Failure:
        """Give what `inner` gives."""
        return await self._inner.recall(query, k, kept_here)

    def _holds_secret(self, item: MemoryItem) -> bool:
        words = [item.text] if item.quote is None else [item.text, item.quote]
        return any(self._redaction.has_hit(word.encode("utf-8")) for word in words)


def _refused() -> Failure:
    return Failure(
        kind="invalid_input",
        effect="none",
        message="This memory holds a secret's value, so it is not saved.",
        source="redacting",
    )
