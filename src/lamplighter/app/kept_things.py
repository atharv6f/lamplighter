"""The things you deleted that can still come back, of every kind, and emptying them."""

import asyncio
import logging
from collections.abc import Callable, Sequence, Set
from dataclasses import dataclass
from datetime import date, datetime

from lamplighter.app.artifact_stores import ArtifactStores
from lamplighter.app.chat_delete import sessions_of
from lamplighter.core import emptied, sessions_emptied
from lamplighter.ports import (
    DELETED_KEPT,
    ActChange,
    ActStore,
    ArtifactHead,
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
# The kinds kept in a store of their own, which is emptied by itself.
_BY_THEMSELVES: frozenset[ThingKind] = frozenset({"fact", "artifact"})


_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class KeptThings:
    """Everything deleted that can come back, from the places that keep it.

    `memory` keeps the facts you forgot, `artifacts` the artifacts you
    deleted, and `store` every other kind.
    `files_unused` is told which files a thing used once it is emptied, so
    they can go too where nothing else uses them. `remove_packets` removes a
    chat's audit packets, a copy of its words outside the store, and says
    whether they are gone. `clear_log` empties the
    store's log file, which holds the rows an emptying removed until then.
    """

    store: DeletedStore
    memory: MemoryStore
    artifacts: ArtifactStores
    files_unused: Callable[[Set[str]], None]
    remove_packets: Callable[[str], bool]
    clear_log: Callable[[], bool]

    async def listed(self) -> tuple[DeletedThing, ...] | Failure:
        """Give every kept thing, the newest first."""
        kept = await self.store.kept()
        if isinstance(kept, Failure):
            return kept
        items = await self.memory.items()
        if isinstance(items, Failure):
            return items
        heads = await self.artifacts.library.deleted()
        if isinstance(heads, Failure):
            return heads
        facts = [
            _deleted_fact(item) for item in items.items if item.status == "forgotten"
        ]
        things = (*kept, *facts, *map(_deleted_artifact, heads))
        return tuple(sorted(things, key=lambda each: each.at, reverse=True))

    async def due(self, now: datetime) -> tuple[DeletedThing, ...] | Failure:
        """Give what was deleted 30 days ago or more.

        A fact with no line of its delete was forgotten when the app said that
        it stays on this Mac. So only you empty it.
        """
        listed = await self.listed()
        if isinstance(listed, Failure):
            return listed
        due: list[DeletedThing] = []
        for each in listed:
            if each.at > utc_text(now - DELETED_KEPT):
                continue
            if each.name.kind == "fact":
                changes = await self.memory.changes(each.name.id)
                if isinstance(changes, Failure):
                    return changes
                if all(change.what != "deleted" for change in changes):
                    continue
            due.append(each)
        return tuple(due)

    async def emptying(
        self, things: Sequence[DeletedThing], by: ChangedBy, at: str
    ) -> ActChange | Failure:
        """Empty the facts and artifacts among `things`, and give the rest's change.

        Each of those two is emptied in its own store, so they go first and
        one at a time. A kill part way leaves the rest in the list, to be emptied by
        the next call.
        """
        for thing in things:
            if thing.name.kind not in _BY_THEMSELVES:
                continue
            failed = await self._empty_by_itself(thing.name, by, at)
            if failed is not None:
                return failed
        names = tuple(
            each.name for each in things if each.name.kind not in _BY_THEMSELVES
        )
        for name in names:
            blobs = await self.store.blobs_of(name)
            if isinstance(blobs, Failure):
                return blobs
            self.files_unused(blobs)
        sessions = [
            session_id
            for each in things
            if each.name.kind == "chat"
            for session_id in sessions_of(each)
        ]
        for session_id in sessions:
            if not self.remove_packets(session_id):
                _log.warning("A chat's audit packets could not be removed.")
        return ActChange(
            empty=names,
            service=sessions_emptied(sessions, at),
            changes=tuple(
                ThingChange(name, "emptied", at, by, None, None)
                for name in names
                if name.kind in _WITH_CHANGES
            ),
        )

    async def _empty_by_itself(
        self, name: ThingName, by: ChangedBy, at: str
    ) -> Failure | None:
        if name.kind == "fact":
            return await self._empty_fact(name.id, by, at)
        head = await self.artifacts.library.head(name.id)
        if isinstance(head, Failure):
            return head
        # One brought back since the list was read isn't deleted any more.
        if head is None or head.deleted_at is None:
            return None
        return await self.artifacts.store.empty(name.id, by)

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


def _deleted_fact(item: MemoryItem) -> DeletedThing:
    name = ThingName("fact", item.id)
    return DeletedThing(name, item.text, item.private, item.changed_at)


def _deleted_artifact(head: ArtifactHead) -> DeletedThing:
    if head.deleted_at is None:
        raise ValueError(f"the artifact {head.artifact_id} is not deleted")
    name = ThingName("artifact", head.artifact_id)
    return DeletedThing(name, head.title, head.private, head.deleted_at)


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
        due = await parts.things.due(now)
        if isinstance(due, Failure):
            return due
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
