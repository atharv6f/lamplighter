"""The wire of the things you deleted that can still come back."""

import sqlite3
from functools import partial
from pathlib import Path

from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteDeletedStore,
    clear_log,
    remove_packets,
)
from lamplighter.app.artifact_stores import ArtifactStores
from lamplighter.app.comment_delete import NO_HELPERS, CommentDelete
from lamplighter.app.file_sweep import FileSweep
from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.wire_memory import wire_memory
from lamplighter.app.send_delete import SendDelete
from lamplighter.ports import AUDIT_FOLDER, MemoryStore


def wire_deleted(sources: WireSources) -> KeptThings:
    """Give the kept things, in the service and in the reader alike.

    The reader only lists them, since it refuses every act.
    """
    connection, service = sources.stores.connection, sources.service
    largest = sources.config.store.max_record_bytes
    return kept_things(
        connection,
        wire_memory(sources).store,
        sources.stores.artifacts,
        CommentDelete(
            NO_HELPERS if service is None else service.comment_helpers,
            sources.stores.log,
            SqliteActStore(connection, sources.clock, largest)
            if service is None
            else service.opened.acts,
        ),
        sources.built.find(FileSweep),
        sources.folder,
    )


def kept_things(
    connection: sqlite3.Connection,
    memory: MemoryStore,
    artifacts: ArtifactStores,
    comments: CommentDelete,
    sweep: FileSweep | None,
    folder: Path,
) -> KeptThings:
    """Give the kept things of the store in `folder`, for the wire and the ticks."""
    return KeptThings(
        store=SqliteDeletedStore(connection),
        memory=memory,
        artifacts=artifacts,
        comments=comments,
        # Both are saved with the same acts, over the same log.
        sends=SendDelete(comments.log, comments.acts),
        files_unused=(lambda _hashes: None) if sweep is None else sweep.unused,
        remove_packets=partial(remove_packets, folder / AUDIT_FOLDER),
        clear_log=partial(clear_log, connection),
    )
