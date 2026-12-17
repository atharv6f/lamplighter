"""The wires of the capability `sessions`: the list's shelf, and a message's parts."""

from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.session_shelf import SessionShelf


def wire_sessions(sources: WireSources) -> ChatParts | None:
    """Give the parts a message from you needs, or None in the reader.

    The reader serves reads alone while the service is down, so it saves
    no message, and its link offers the reads of `sessions` without them.
    """
    service = sources.service
    if service is None:
        return None
    return ChatParts(
        wake_lanes=service.wake_lanes,
        ask_stop=service.running.ask_stop,
        day=service.caps,
        max_record_bytes=sources.config.store.max_record_bytes,
    )


def wire_session_shelf(sources: WireSources) -> SessionShelf:
    """Give the list's shelf of folds, in the service and the reader alike."""
    del sources
    return SessionShelf()
