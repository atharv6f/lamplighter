"""The run record's parts, and the sessions the attention list is about."""

import logging

from lamplighter.adapters import FileBlobStore
from lamplighter.adapters.anthropic import ADAPTER as ANTHROPIC
from lamplighter.adapters.builtin_tools import BuiltinUndoer, open_work_folder
from lamplighter.adapters.openai_chat import GOOGLE
from lamplighter.adapters.responses import CHATGPT, OPENAI
from lamplighter.adapters.sqlite import SqliteDiskFolderStore, SqliteEffectLedger
from lamplighter.app.folder_handles import undoer_on
from lamplighter.app.link.attention_sessions import AttentionSessions
from lamplighter.app.link.own_parts import WireSources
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
        # None of these gives a model's thinking itself: what they send is a
        # summary, or empty. Those of OpenRouter may do either, so its text is
        # never called one.
        summarized_by=frozenset({ANTHROPIC, OPENAI.name, CHATGPT.name, GOOGLE.name}),
    )


def wire_attention_sessions(sources: WireSources) -> AttentionSessions:
    """Give the sessions the attention list is about, in service and reader alike."""
    del sources
    return AttentionSessions()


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
