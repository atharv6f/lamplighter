"""Deleting a chat: what the list of deleted things shows of it, and its change.

The app and `lamplighter store delete` both delete a chat with this.
"""

from collections.abc import Sequence, Set
from dataclasses import dataclass

from lamplighter.core import session_deleted
from lamplighter.core.session_privacy import session_is_private
from lamplighter.ports import (
    ActChange,
    DeletedThing,
    Event,
    LogUnchanged,
    SessionDelete,
    ThingName,
)
from lamplighter.ports.owner_records import Session


@dataclass(frozen=True)
class ChatToDelete:
    """A chat as it was read, before it is deleted.

    `events` is how many events its own stream held then. The delete holds
    the chat to that count, so a chat that moved on since is not deleted.
    """

    name: ThingName
    title: str
    private: bool
    folder: str | None
    events: int


def title_of(session: Session) -> str:
    """Give the chat's name, or the start of its first message, or nothing."""
    first = session.first_words
    return session.name or (first.text if first is not None else "")


def was_private(session: Session, events: Sequence[Event]) -> bool:
    """Say whether the chat is kept on this Mac now, or a run of it ever was.

    What was said then stays kept from every other chat after you send this one out.
    """
    return session.private or session_is_private(events)


def delete_change(chat: ChatToDelete, unshown: Set[str], at: str) -> ActChange:
    """Give the change that deletes the chat and keeps it to be brought back.

    `unshown` is as `SessionDelete` has it.
    """
    thing = DeletedThing(
        chat.name, chat.title, chat.private, at, kept={"folder": chat.folder}
    )
    return ActChange(
        delete=SessionDelete(thing, frozenset(unshown)),
        service=session_deleted(chat.name.id, chat.events, at),
        holds=(LogUnchanged(chat.name.id, chat.events),),
    )
