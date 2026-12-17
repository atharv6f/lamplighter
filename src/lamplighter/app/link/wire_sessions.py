"""The wire of the capability `sessions`: its parts, from the running service."""

from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.own_parts import WireSources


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
        day=service.caps,
        max_record_bytes=sources.config.store.max_record_bytes,
    )
