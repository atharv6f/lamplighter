"""Which links an event sets, so the log's writer saves them with it."""

from lamplighter.core.event_types import SESSION_NAMED
from lamplighter.ports import LinksSet, NewEvent, thing_name


def links_in(event: NewEvent) -> tuple[LinksSet, ...]:
    """Give the links the event sets, or nothing for one that has to do with none.

    A `session_named` files a chat in a folder, or takes it out. One with no
    `folder` key only names the chat, and leaves its folder as it was. One
    whose ids are no ids sets nothing: it was not written by this code.
    """
    if event.type != SESSION_NAMED or "folder" not in event.payload:
        return ()
    session, folder = event.payload.get("session"), event.payload["folder"]
    chat = thing_name("chat", session) if isinstance(session, str) else None
    if chat is None:
        return ()
    if folder is None:
        return (LinksSet(chat, "in", (), event.at),)
    into = thing_name("folder", folder) if isinstance(folder, str) else None
    return () if into is None else (LinksSet(chat, "in", (into,), event.at),)
