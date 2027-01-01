"""The undo's wire: its own parts from the store and the work folder."""

from lamplighter.adapters import FileBlobStore
from lamplighter.adapters.sqlite import SqliteEffectLedger
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.shown_plans import ShownPlans
from lamplighter.app.link.undo_parts import UndoParts, nothing_put_back
from lamplighter.app.link.wire_run_record import work_folder_undoer
from lamplighter.core import UndoDeps


def wire_undo(sources: WireSources) -> UndoParts:
    """Give the undo's parts, in the service and in the reader alike.

    A plan is only read, so the reader works one out too. Only the running
    service carries one out.
    """
    store = sources.config.store
    blobs = FileBlobStore(sources.folder / "blobs", sources.clock, store.max_blob_bytes)
    undoer = work_folder_undoer(sources, blobs)
    own = None
    if undoer is not None:
        ledger = SqliteEffectLedger(
            sources.stores.connection, sources.clock, store.max_record_bytes
        )
        own = UndoDeps(sources.stores.log, ledger, blobs, sources.clock, undoer)
    service = sources.service
    return UndoParts(
        service=(lambda: None) if service is None else service.undo,
        own=own,
        shown=ShownPlans(sources.clock),
        own_page_takes=nothing_put_back if service is None else service.own_page_takes,
    )
