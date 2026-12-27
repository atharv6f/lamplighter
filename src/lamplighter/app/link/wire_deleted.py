"""The wire of the things you deleted that can still come back."""

import sqlite3
from functools import partial

from lamplighter.adapters.sqlite import SqliteDeletedStore, clear_log
from lamplighter.app.file_sweep import FileSweep
from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.wire_memory import wire_memory
from lamplighter.ports import MemoryStore


def wire_deleted(sources: WireSources) -> KeptThings:
    """Give the kept things, in the service and in the reader alike.

    The reader only lists them, since it refuses every act.
    """
    return kept_things(
        sources.stores.connection,
        wire_memory(sources).store,
        sources.built.find(FileSweep),
    )


def kept_things(
    connection: sqlite3.Connection, memory: MemoryStore, sweep: FileSweep | None
) -> KeptThings:
    """Give the kept things of the store on `connection`, for the wire and the ticks."""
    return KeptThings(
        store=SqliteDeletedStore(connection),
        memory=memory,
        files_unused=(lambda _hashes: None) if sweep is None else sweep.unused,
        clear_log=partial(clear_log, connection),
    )
