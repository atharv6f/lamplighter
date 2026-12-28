"""The run record's parts, from the store and the work folder, and its folds of runs."""

import logging

from lamplighter.adapters import FileBlobStore
from lamplighter.adapters.anthropic import ADAPTER as ANTHROPIC
from lamplighter.adapters.builtin_tools import BuiltinUndoer, open_work_folder
from lamplighter.adapters.sqlite import SqliteDiskFolderStore, SqliteEffectLedger
from lamplighter.app.folder_handles import undoer_on
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.run_attention import IdleFolds
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.app.opened_folders import UndoInFolders
from lamplighter.ports import BlobStore, Undoer

_log = logging.getLogger(__name__)


def wire_run_record(sources: WireSources) -> RunRecordParts:
    """Give the run record's parts, in the service and in the reader alike.

    A run's record is only read, so the reader serves it too. The work
    folder's handle is held for as long as the process runs.
    """
    store = sources.config.store
    blobs = FileBlobStore(sources.folder / "blobs", sources.clock, store.max_blob_bytes)
    effects = SqliteEffectLedger(
        sources.stores.connection, sources.clock, store.max_record_bytes
    )
    return RunRecordParts(
        effects=effects,
        blobs=blobs,
        undoer=work_folder_undoer(sources, blobs),
        # Claude models never give their thinking itself: the text of a
        # thinking block is a summary, or empty.
        summarized_by=frozenset({ANTHROPIC}),
    )


def wire_idle_folds(sources: WireSources) -> IdleFolds:
    """Give the attention list's folds of runs, in the service and the reader alike."""
    del sources
    return IdleFolds()


def work_folder_undoer(sources: WireSources, blobs: BlobStore) -> Undoer | None:
    """Give an undoer on the work folder and those you opened, or None without it.

    The folder's handle is held for as long as the process runs. A folder
    that cannot be opened is logged, and what needs it says it is not known.
    """
    work_dir = sources.config.tools.work_dir
    try:
        folder = open_work_folder(work_dir)
    except OSError as error:
        _log.warning("The work folder %s could not be opened: %s", work_dir, error)
        return None
    opened = SqliteDiskFolderStore(sources.stores.connection)
    return UndoInFolders(BuiltinUndoer(folder, blobs), opened, undoer_on(blobs))
