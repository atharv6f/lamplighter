"""The attention list's own part, built from the store's database."""

from lamplighter.adapters.sqlite import SqlitePutOffStore
from lamplighter.app.link.attention import PutOffParts
from lamplighter.app.link.own_parts import WireSources


def wire_put_off(sources: WireSources) -> PutOffParts:
    """Give the store of what you put off, in the service and in the reader alike."""
    return PutOffParts(store=SqlitePutOffStore(sources.stores.connection))
