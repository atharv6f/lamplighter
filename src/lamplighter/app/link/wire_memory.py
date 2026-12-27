"""What the capability `memory` works on, as the service and the reader build it."""

from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.app.link.own_parts import WireSources
from lamplighter.core.link import FactUses
from lamplighter.ports import MemoryStore


@dataclass(frozen=True)
class MemoryParts:
    """The memory store, the secret rule and the uses.

    `looks_secret` is the rule that keeps a secret out of memory. `uses`
    gives each fact's runs.
    """

    store: MemoryStore
    looks_secret: Callable[[str], str | None]
    uses: FactUses


def wire_memory(sources: WireSources) -> MemoryParts:
    """Build the memory's parts: the service's own store, or one the reader only reads.

    In the service, the store is the one its runs remember into, behind
    the same redaction. The reader opens the folder's files to read them. It
    takes no act, so its secret rule refuses.
    """
    folder = sources.folder / "memory"
    uses = FactUses(sources.stores.log)
    if sources.service is None:
        return MemoryParts(
            store=FileMemoryStore(folder),
            looks_secret=lambda _text: _READER,
            uses=uses,
        )
    stores = sources.service.opened.stores
    return MemoryParts(
        store=stores.memory,
        looks_secret=stores.looks_secret,
        uses=uses,
    )


_READER = "The reader changes nothing."
