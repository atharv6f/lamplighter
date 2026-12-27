"""Deleting a chat: what the list of deleted things shows of it, and its change.

The app and `lamplighter store delete` both delete a chat with this.
"""

from collections.abc import Sequence, Set
from dataclasses import dataclass
from typing import cast

from lamplighter.core import SavedSession, sessions_deleted
from lamplighter.core.session_privacy import session_is_private
from lamplighter.ports import (
    ActChange,
    DeletedThing,
    Event,
    JsonObject,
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
    `helpers` are the sessions of the helpers its runs started, held alike.
    """

    name: ThingName
    title: str
    private: bool
    folder: str | None
    events: int
    helpers: tuple[SavedSession, ...]


def title_of(session: Session) -> str:
    """Give the chat's name, or the start of its first message, or nothing."""
    first = session.first_words
    return session.name or (first.text if first is not None else "")


def was_private(session: Session, events: Sequence[Event]) -> bool:
    """Say whether the chat is private now, or a run of it ever was.

    What was said then stays private after you turn Private off.
    """
    return session.private or session_is_private(events)


def delete_change(chat: ChatToDelete, unshown: Set[str], at: str) -> ActChange:
    """Give the change that deletes the chat and keeps it to be brought back.

    `unshown` is as `SessionDelete` has it.
    """
    helpers = tuple(each.session_id for each in chat.helpers)
    kept: JsonObject = {"folder": chat.folder, "helpers": list(helpers)}
    thing = DeletedThing(chat.name, chat.title, chat.private, at, kept=kept)
    sessions = (SavedSession(chat.name.id, chat.events), *chat.helpers)
    return ActChange(
        delete=SessionDelete(thing, frozenset(unshown), helpers),
        service=sessions_deleted(sessions, at),
        holds=tuple(LogUnchanged(each.session_id, each.events) for each in sessions),
    )


def sessions_of(chat: DeletedThing) -> tuple[str, ...]:
    """Give the sessions a deleted chat took with it: its own, then its helpers'."""
    # A chat deleted before its helpers went with it says nothing of them.
    helpers = cast(list[str], chat.kept.get("helpers", []))
    return (chat.name.id, *helpers)
