"""The wire of the things you deleted that can still come back."""

import sqlite3
from functools import partial
from pathlib import Path

from lamplighter.adapters.sqlite import SqliteDeletedStore, clear_log, remove_packets
from lamplighter.app.artifact_stores import ArtifactStores
from lamplighter.app.file_sweep import FileSweep
from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.wire_memory import wire_memory
from lamplighter.ports import AUDIT_FOLDER, MemoryStore


def wire_deleted(sources: WireSources) -> KeptThings:
    """Give the kept things, in the service and in the reader alike.

    The reader only lists them, since it refuses every act.
    """
    return kept_things(
        sources.stores.connection,
        wire_memory(sources).store,
        sources.stores.artifacts,
        sources.built.find(FileSweep),
        sources.folder,
    )


def kept_things(
    connection: sqlite3.Connection,
    memory: MemoryStore,
    artifacts: ArtifactStores,
    sweep: FileSweep | None,
    folder: Path,
) -> KeptThings:
    """Give the kept things of the store in `folder`, for the wire and the ticks."""
    return KeptThings(
        store=SqliteDeletedStore(connection),
        memory=memory,
        artifacts=artifacts,
        files_unused=(lambda _hashes: None) if sweep is None else sweep.unused,
        remove_packets=partial(remove_packets, folder / AUDIT_FOLDER),
        clear_log=partial(clear_log, connection),
    )
