"""Which links an event sets, so the log's writer saves them with it."""

from lamplighter.core.event_types import SESSION_NAMED
from lamplighter.core.session_links import links_of
from lamplighter.core.user_message import about_of
from lamplighter.ports import USER_MESSAGE, LinksSet, NewEvent, ThingName, thing_name


def links_in(session_id: str, seq: int, event: NewEvent) -> tuple[LinksSet, ...]:
    """Give the links the event sets, or nothing for one that has to do with none.

    `session_id` and `seq` are its place in the log. One whose ids are no ids
    sets nothing: it was not written by this code.
    """
    if event.type == USER_MESSAGE:
        return _in_message(session_id, seq, event)
    if event.type == SESSION_NAMED and "folder" in event.payload:
        return _in_folder(event)
    return ()


def _in_message(session_id: str, seq: int, event: NewEvent) -> tuple[LinksSet, ...]:
    # The links are the message's own, so a part of the chat has them. They
    # stay when you change the message later: whoever reads them asks the chat
    # which of its messages still count.
    if thing_name("chat", session_id) is None:
        return ()
    message = ThingName("chat", session_id, part=str(seq))
    used = tuple(
        ThingName(link.kind, link.id, at=link.at or None)
        for link in links_of(event.payload)
    )
    about = about_of(event.payload)
    # One of the app's pages is no saved thing, so no link to it is kept.
    opened = (
        None
        if about is None or about.kind == "page"
        else thing_name(about.kind, about.id)
    )
    found: list[LinksSet] = []
    if used:
        found.append(LinksSet(message, "used", used, event.at))
    if opened is not None:
        found.append(LinksSet(message, "about", (opened,), event.at))
    return tuple(found)


def _in_folder(event: NewEvent) -> tuple[LinksSet, ...]:
    # A `session_named` files a chat in a folder, or takes it out. One with no
    # `folder` key only names the chat, and leaves its folder as it was.
    session, folder = event.payload.get("session"), event.payload["folder"]
    chat = thing_name("chat", session) if isinstance(session, str) else None
    if chat is None:
        return ()
    if folder is None:
        return (LinksSet(chat, "in", (), event.at),)
    into = thing_name("folder", folder) if isinstance(folder, str) else None
    return () if into is None else (LinksSet(chat, "in", (into,), event.at),)
