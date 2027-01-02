"""Reads what a remembered fact is, from the memory store."""

from dataclasses import dataclass

from lamplighter.core import Deleted, Thing
from lamplighter.ports import KEPT_STATUSES, Failure, MemoryStore, ThingName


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
        if item.status not in KEPT_STATUSES:
            return Deleted(name, item.kept_here)
        return Thing(name, item.text, item.kept_here, item.tainted, item.changed_at)
