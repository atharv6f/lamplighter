"""The parts of sending an artifact out, and of any call the app hands over."""

from lamplighter.app.link.artifact_sends import SendParts
from lamplighter.app.link.came_back import CameBackParts
from lamplighter.app.link.handed_calls import HandedCallParts
from lamplighter.app.link.own_parts import WireSources
from lamplighter.core import GrantedSet


def wire_artifact_sends(sources: WireSources) -> SendParts:
    """Give the parts. The reader sends nothing, so it needs no form."""
    service = sources.service
    return SendParts(
        sources.stores.artifacts.sends,
        {} if service is None else service.opened.artifacts.forms,
    )


def wire_handed_calls(sources: WireSources) -> HandedCallParts | None:
    """Give what a press hands a call over with, which only the service can take."""
    service = sources.service
    if service is None:
        return None

    def given() -> tuple[GrantedSet, ...]:
        now = service.connectors()
        held = now.held_back.servers()
        both = (*now.sets, *now.by_hand)
        return tuple(each for each in both if each.server not in held)

    return HandedCallParts(given, sources.config.store.max_record_bytes)


def wire_came_back(sources: WireSources) -> CameBackParts | None:
    """Give what reads a copy back, which only the service does: it keeps the file."""
    service = sources.service
    if service is None:
        return None
    opened = service.opened
    return CameBackParts(
        opened.artifacts.words, opened.stores.blobs, service.connectors
    )
