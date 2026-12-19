"""What the capability `memory` works on, as the service and the reader build it."""

from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.adapters.memory_files import FileMemoryStore, append_change
from lamplighter.app.link.own_parts import WireSources
from lamplighter.core.link import FactUses
from lamplighter.ports import Failure, JsonObject, MemoryStore


@dataclass(frozen=True)
class MemoryParts:
    """The memory store, the record of your changes, the secret rule and the uses.

    `record` adds one line to the memory folder's `changes.jsonl`, as each
    `lamplighter memory` command does. `looks_secret` is the rule that
    keeps a secret out of memory. `uses` gives each fact's runs.
    """

    store: MemoryStore
    record: Callable[[JsonObject], None | Failure]
    looks_secret: Callable[[str], str | None]
    uses: FactUses


def wire_memory(sources: WireSources) -> MemoryParts:
    """Build the memory's parts: the service's own store, or one the reader only reads.

    In the service, the store is the one its runs remember into, behind
    the same redaction, and a change gets its line in `changes.jsonl`
    under the store's lock, as a `lamplighter memory` command writes it.
    The reader opens the folder's files to read them. It takes no act, so
    its record and its secret rule refuse.
    """
    folder = sources.folder / "memory"
    uses = FactUses(sources.stores.log)
    if sources.service is None:
        return MemoryParts(
            store=FileMemoryStore(folder),
            record=_reader_writes_nothing,
            looks_secret=lambda _text: _READER,
            uses=uses,
        )
    stores = sources.service.opened.stores
    return MemoryParts(
        store=stores.memory,
        record=lambda line: append_change(folder, line),
        looks_secret=stores.looks_secret,
        uses=uses,
    )


_READER = "The reader changes nothing."


def _reader_writes_nothing(line: JsonObject) -> Failure:
    # The reader's gate refuses every act before a handler runs, so this
    # answers only a bug, and says so rather than write.
    return Failure("unavailable", "none", _READER, "memory")
