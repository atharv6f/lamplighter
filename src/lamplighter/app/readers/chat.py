"""Reads what a chat is: its title, its marks and how far it has come."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.app.chat_delete import title_of, was_private
from lamplighter.app.readers.gone import gone
from lamplighter.core import Deleted, Thing
from lamplighter.core.link.projector import fold
from lamplighter.core.link.session_fold import Outside, new_fold
from lamplighter.core.taint import holds_outside_text
from lamplighter.ports import (
    DeletedStore,
    Event,
    EventLog,
    Failure,
    ThingName,
    service_session_id,
    side_log_id,
)
from lamplighter.ports.owner_records import Session


@dataclass(frozen=True)
class ChatReader:
    """Reads chats, a job's runs included, from the log."""

    log: EventLog
    deleted: DeletedStore

    async def __call__(self, name: ThingName) -> Thing | Deleted | None | Failure:
        """Give the chat, titled by its name or by the start of its first message.

        It is private when it is now, or when a run of it ever was: what was
        said then stays on this Mac, and a yes to send the chat to another
        model is for that chat alone.
        """
        events = await self.log.read(name.id, 0)
        if isinstance(events, Failure):
            return events
        if not events:
            return await gone(self.deleted, name)
        side = await self.log.read(side_log_id(name.id), 0)
        if isinstance(side, Failure):
            return side
        session = _session(name.id, (*events, *side))
        last = events[-1].seq
        if session is None or not _reaches(name, last):
            return None
        return Thing(
            name=name,
            title=title_of(session),
            private=was_private(session, events),
            outside=any(map(holds_outside_text, events)),
            version=str(last),
        )

    async def title(self, session_id: str) -> str | Failure:
        """Give what you call the session, or its id for one that is no chat."""
        found = await self(ThingName("chat", session_id))
        if isinstance(found, Failure):
            return found
        return found.title if isinstance(found, Thing) else session_id


def _session(session_id: str, events: Sequence[Event]) -> Session | None:
    # None for a stream that is no chat, such as a side log, and for the
    # service's own, which holds its notices.
    if session_id == service_session_id():
        return None
    state = new_fold(session_id, Outside())
    for event in sorted(events, key=lambda event: event.pos):
        state = fold(state, event).fold
    return state.session


def _reaches(name: ThingName, last: int) -> bool:
    return (name.part is None or int(name.part) <= last) and (
        name.at is None or name.at <= last
    )
