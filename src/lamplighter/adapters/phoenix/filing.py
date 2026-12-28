"""Names the Phoenix project and session that a chat's spans are filed in. Pure."""

import hashlib
from dataclasses import dataclass

from lamplighter.ports import JsonObject, TracePlace

# Phoenix files a trace in the session this names, and shows the name.
_SESSION = "session.id"
_CHAT = "lamp.chat_id"
# How long the mark is that a session's name ends in. A job that runs each
# minute has 1,440 runs of one title a day, and with four characters two of
# them would have one name most days. With eight it is one day in thousands.
_MARK_SHOWN = 8


@dataclass(frozen=True, slots=True)
class Filing:
    """A project and a session of Phoenix, by name, and the chat they are for."""

    project: str
    session: str
    chat: str

    @property
    def attributes(self) -> JsonObject:
        """What each span holds so that Phoenix files it here."""
        return {_SESSION: self.session, _CHAT: self.chat}


def filing_of(place: TracePlace, one_project: str | None) -> Filing:
    """Give where a place is in Phoenix: its folder is a project, its chat a session.

    With `one_project` every chat is filed in that project, whatever its folder.

    Phoenix keeps one session of a name over all its projects, so two chats
    of one title would be one session there. The mark tells them apart.
    """
    return Filing(
        project=one_project or place.folder,
        session=f"{place.title} {_mark_of(place.chat_id, one_project)}",
        chat=_chat_there(place.chat_id, one_project),
    )


def may_be_of(chat_id: str, one_project: str | None) -> str:
    """Give Phoenix's condition for a session whose name ends as the chat's does."""
    return f"{_mark_of(chat_id, one_project)!r} in session_id"


def is_of(chat_id: str, one_project: str | None) -> str:
    """Give Phoenix's condition for a span filed for the chat."""
    group, name = _CHAT.split(".")
    return f"attributes[{group!r}][{name!r}] == {_chat_there(chat_id, one_project)!r}"


def _chat_there(chat_id: str, one_project: str | None) -> str:
    """Give the chat's id as Phoenix is told it.

    The trial sends to the same Phoenix as yours, with a project of its own.
    A job's run at one time has one id in both, so the project is part of it.
    """
    return chat_id if one_project is None else f"{one_project}/{chat_id}"


def _mark_of(chat_id: str, one_project: str | None) -> str:
    # Of a hash, since an id you gave a chat may start as another one does.
    there = _chat_there(chat_id, one_project).encode()
    return f"({hashlib.sha256(there).hexdigest()[:_MARK_SHOWN]})"
