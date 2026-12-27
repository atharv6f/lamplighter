"""What a session's messages link, read from its own events. Pure."""

from collections.abc import Sequence

from lamplighter.core.live_path import live_path
from lamplighter.core.session_links import links_of, newer_of
from lamplighter.ports import USER_MESSAGE, Event, LinkedKind


def told_of(path: Sequence[Event]) -> dict[str, int]:
    """Give each linked chat's id with the last of its events the model was told of.

    `path` is the part of the session its model reads.
    """
    told: dict[str, int] = {}
    for event in path:
        if event.type != USER_MESSAGE:
            continue
        shown = [(e.id, e.at or 0) for e in links_of(event.payload) if e.kind == "chat"]
        newer = [(each.chat, each.at) for each in newer_of(event.payload)]
        for chat, at in (*shown, *newer):
            told[chat] = max(at, told.get(chat, 0))
    return told


def linked_in(events: Sequence[Event]) -> dict[tuple[LinkedKind, str], str]:
    """Give each thing the session's messages link, with when one last did.

    A message of an earlier version of the session counts no more.
    """
    return {
        (link.kind, link.id): event.at
        for event in live_path(events)
        if event.type == USER_MESSAGE
        for link in links_of(event.payload)
    }
