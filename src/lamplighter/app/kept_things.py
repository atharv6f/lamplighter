"""The things you deleted that can still come back, of every kind, and emptying them."""

import asyncio
import logging
from collections.abc import Callable, Sequence, Set
from dataclasses import dataclass
from datetime import date, datetime

from lamplighter.app.artifact_stores import ArtifactStores
from lamplighter.app.chat_delete import sessions_of
from lamplighter.app.comment_delete import ON_ARTIFACT, CommentDelete
from lamplighter.app.send_delete import SendDelete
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
    comment_session_id,
    utc_text,
)

# The kinds whose changes are in the store's own list. A chat's are its
# events, and a skill's are the configs that held it.
_WITH_CHANGES: frozenset[ThingKind] = frozenset({"folder", "job", "comment"})
# The kinds kept in a store of their own, which is emptied by itself.
_BY_THEMSELVES: frozenset[ThingKind] = frozenset({"fact", "artifact"})
# The kinds kept with a session: a chat is one, and a comment's helper has one.
_WITH_SESSION: frozenset[ThingKind] = frozenset({"chat", "comment"})


_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class KeptThings:
    """Everything deleted that can come back, from the places that keep it.

    `memory` keeps the facts you forgot, `artifacts` the artifacts you
    deleted, and `store` every other kind. `comments` deletes those an
    artifact still has before the artifact is emptied, and `sends` the sessions
    that sent it out.
    `files_unused` is told which files a thing used once it is emptied, so
    they can go too where nothing else uses them. `remove_packets` removes a
    session's audit packets, a copy of its words outside the store, and says
    whether they are gone. `clear_log` empties the
    store's log file, which holds the rows an emptying removed until then.
    """

    store: DeletedStore
    memory: MemoryStore
    artifacts: ArtifactStores
    comments: CommentDelete
    sends: SendDelete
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
        left: list[DeletedThing] = []
        for thing in things:
            if thing.name.kind in _BY_THEMSELVES:
                continue
            kept = await self.store.get(thing.name)
            if isinstance(kept, Failure):
                return kept
            # A comment has gone already when its artifact was emptied above.
            if kept is not None and kept.emptied_at is None:
                left.append(thing)
        return await self._emptying_all(left, by, at)

    async def _emptying_all(
        self, things: Sequence[DeletedThing], by: ChangedBy, at: str
    ) -> ActChange | Failure:
        names = tuple(each.name for each in things)
        for name in names:
            blobs = await self.store.blobs_of(name)
            if isinstance(blobs, Failure):
                return blobs
            self.files_unused(blobs)
        sessions = [
            session_id
            for each in things
            if each.name.kind in _WITH_SESSION
            for session_id in _sessions_of(each)
        ]
        for session_id in sessions:
            if not self.remove_packets(session_id):
                _log.warning("A session's audit packets could not be removed.")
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
        failed = await self._empty_comments(head, by, at)
        if failed is not None:
            return failed
        failed = await self._empty_sends(head, by, at)
        if failed is not None and failed.kind == "conflict":
            # A send's session holds a message still to be sent, or an undo that
            # is going on. Its words stay for now, so the artifact stays in the
            # list, and the next day's emptying takes both.
            _log.warning("An artifact is still in use, so it was not emptied yet.")
            return None
        if failed is not None:
            return failed
        return await self.artifacts.store.empty(name.id, by)

    async def _empty_comments(
        self, head: ArtifactHead, by: ChangedBy, at: str
    ) -> Failure | None:
        # Each comment's helper has the artifact's text in its session. They
        # are emptied first: once the artifact is, nothing leads to them.
        on = await self.artifacts.comments.on(head.artifact_id)
        if isinstance(on, Failure):
            return on
        for comment in on:
            failed = await self.comments.save(comment, head.kept_here, by, at)
            if failed is not None:
                return failed
        kept = await self.store.kept()
        if isinstance(kept, Failure):
            return kept
        comments = [
            each
            for each in kept
            if each.name.kind == "comment"
            and each.kept[ON_ARTIFACT] == head.artifact_id
        ]
        if not comments:
            return None
        change = await self._emptying_all(comments, by, at)
        if isinstance(change, Failure):
            return change
        saved = await self.comments.acts.save(None, change)
        return saved if isinstance(saved, Failure) else None

    async def _empty_sends(
        self, head: ArtifactHead, by: ChangedBy, at: str
    ) -> Failure | None:
        # What went out is in the session that asked you, words and all.
        sends = await self.artifacts.sends.of(head.artifact_id)
        if isinstance(sends, Failure):
            return sends
        aside: list[DeletedThing] = []
        for send in sends:
            if send.session_id is None:
                continue
            failed = await self.sends.save(send.session_id, head.kept_here, at)
            if failed is not None:
                return failed
            kept = await self.store.get(ThingName("chat", send.session_id))
            if isinstance(kept, Failure):
                return kept
            if kept is not None and kept.emptied_at is None:
                aside.append(kept)
        if not aside:
            return None
        change = await self._emptying_all(aside, by, at)
        if isinstance(change, Failure):
            return change
        saved = await self.comments.acts.save(None, change)
        return saved if isinstance(saved, Failure) else None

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


def _sessions_of(thing: DeletedThing) -> tuple[str, ...]:
    if thing.name.kind == "comment":
        return (comment_session_id(thing.name.id),)
    return sessions_of(thing)


def _deleted_fact(item: MemoryItem) -> DeletedThing:
    name = ThingName("fact", item.id)
    return DeletedThing(name, item.text, item.kept_here, item.changed_at)


def _deleted_artifact(head: ArtifactHead) -> DeletedThing:
    if head.deleted_at is None:
        raise ValueError(f"the artifact {head.artifact_id} is not deleted")
    name = ThingName("artifact", head.artifact_id)
    return DeletedThing(name, head.title, head.kept_here, head.deleted_at)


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
