"""The things you deleted that can still come back, of every kind, and emptying them."""

import asyncio
from collections.abc import Callable, Sequence, Set
from dataclasses import dataclass
from datetime import date

from lamplighter.core import emptied, sessions_emptied
from lamplighter.ports import (
    DELETED_KEPT,
    ActChange,
    ActStore,
    ByLamplighter,
    ChangedBy,
    Clock,
    DeletedStore,
    DeletedThing,
    Failure,
    MemoryItem,
    MemoryStore,
    ThingChange,
    ThingKind,
    ThingName,
    utc_text,
)

# The kinds whose changes are in the store's own list. A chat's are its
# events, and a skill's are the configs that held it.
_WITH_CHANGES: frozenset[ThingKind] = frozenset({"folder", "job"})


@dataclass(frozen=True)
class KeptThings:
    """Everything deleted that can come back, from the two places that keep it.

    `memory` keeps the facts you forgot, and `store` every other kind.
    `files_unused` is told which files a thing used once it is emptied, so
    they can go too where nothing else uses them. `clear_log` empties the
    store's log file, which holds the rows an emptying removed until then.
    """

    store: DeletedStore
    memory: MemoryStore
    files_unused: Callable[[Set[str]], None]
    clear_log: Callable[[], bool]

    async def listed(self) -> tuple[DeletedThing, ...] | Failure:
        """Give every kept thing, the newest first."""
        kept = await self.store.kept()
        if isinstance(kept, Failure):
            return kept
        items = await self.memory.items()
        if isinstance(items, Failure):
            return items
        facts = [
            _as_deleted(item) for item in items.items if item.status == "forgotten"
        ]
        return tuple(sorted((*kept, *facts), key=lambda each: each.at, reverse=True))

    async def emptying(
        self, things: Sequence[DeletedThing], by: ChangedBy, at: str
    ) -> ActChange | Failure:
        """Empty the facts among `things`, and give the change that empties the rest.

        The facts are in files of their own, so they go first and one at a
        time. A kill part way leaves the rest in the list, to be emptied by
        the next call.
        """
        for thing in things:
            if thing.name.kind != "fact":
                continue
            failed = await self._empty_fact(thing.name.id, by, at)
            if failed is not None:
                return failed
        names = tuple(each.name for each in things if each.name.kind != "fact")
        for name in names:
            blobs = await self.store.blobs_of(name)
            if isinstance(blobs, Failure):
                return blobs
            self.files_unused(blobs)
        chats = [name.id for name in names if name.kind == "chat"]
        return ActChange(
            empty=names,
            service=sessions_emptied(chats, at),
            changes=tuple(
                ThingChange(name, "emptied", at, by, None, None)
                for name in names
                if name.kind in _WITH_CHANGES
            ),
        )

    async def _empty_fact(self, item_id: str, by: ChangedBy, at: str) -> Failure | None:
        item = await self.memory.get(item_id)
        if isinstance(item, Failure):
            return item
        # One brought back since the list was read isn't deleted any more.
        if item.status != "forgotten":
            return None
        changed = await self.memory.change(item, emptied(item, at), by)
        if isinstance(changed, Failure) and changed.kind != "conflict":
            return changed
        return None


def _as_deleted(item: MemoryItem) -> DeletedThing:
    name = ThingName("fact", item.id)
    return DeletedThing(name, item.text, item.private, item.changed_at)


@dataclass(frozen=True)
class EmptierParts:
    """What the daily emptying needs.

    `lock` is the act lock, since it writes the stores as an act does.
    `saved` is called after a change, to wake the parts that show it.
    """

    things: KeptThings
    acts: ActStore
    clock: Clock
    lock: asyncio.Lock
    saved: Callable[[], None]


class DailyEmptier:
    """Empties what was deleted 30 days ago, at the first tick of each UTC day.

    A failed store ends the ticks, and with them the service, as anywhere
    else. Emptying a kill cut short is done again at the next start.
    """

    def __init__(self, parts: EmptierParts) -> None:
        """Empty with these parts."""
        self._parts = parts
        self._done_on: date | None = None

    async def __call__(self, at: float) -> Failure | None:
        """Empty what is due, unless today's was done."""
        del at
        today = self._parts.clock.now().date()
        if self._done_on == today:
            return None
        async with self._parts.lock:
            failed = await self._empty_due()
        if failed is None:
            self._done_on = today
        return failed

    async def _empty_due(self) -> Failure | None:
        parts = self._parts
        now = parts.clock.now()
        listed = await parts.things.listed()
        if isinstance(listed, Failure):
            return listed
        due = [each for each in listed if each.at <= utc_text(now - DELETED_KEPT)]
        if not due:
            return None
        change = await parts.things.emptying(due, ByLamplighter(), utc_text(now))
        if isinstance(change, Failure):
            return change
        saved = await parts.acts.save(None, change)
        if isinstance(saved, Failure):
            return saved
        parts.things.clear_log()
        parts.saved()
        return None
