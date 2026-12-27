"""Reads what a remembered fact is, from the memory store."""

from dataclasses import dataclass

from lamplighter.core import Deleted, Thing
from lamplighter.ports import Failure, MemoryStatus, MemoryStore, ThingName

# A held fact waits for your yes, and it is there until you say no.
_KEPT: frozenset[MemoryStatus] = frozenset({"active", "quarantined"})


@dataclass(frozen=True)
class FactReader:
    """Reads facts. One you forgot, refused or replaced reads as deleted."""

    store: MemoryStore

    async def __call__(self, name: ThingName) -> Thing | Deleted | None | Failure:
        """Give the fact, titled by its own words."""
        item = await self.store.get(name.id)
        if isinstance(item, Failure):
            # The store says `invalid_input` for an id that names no fact.
            return None if item.kind == "invalid_input" else item
        if item.status not in _KEPT:
            return Deleted(name, item.private)
        return Thing(name, item.text, item.private, item.tainted, item.changed_at)
