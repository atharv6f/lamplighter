"""The parts of the links of a chat, built on the store's database and memory."""

from lamplighter.adapters.sqlite import (
    SqliteArtifactLibrary,
    SqliteJobStore,
    SqliteLinkStore,
)
from lamplighter.app.link.chat_links import ChatLinkParts
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.wire_memory import wire_memory


def wire_chat_links(sources: WireSources) -> ChatLinkParts:
    """Give the parts in the service and in the reader alike: both only read."""
    return ChatLinkParts(
        links=SqliteLinkStore(sources.stores.connection),
        facts=wire_memory(sources).store,
        artifacts=SqliteArtifactLibrary(sources.stores.connection),
        jobs=SqliteJobStore(sources.stores.connection),
    )
