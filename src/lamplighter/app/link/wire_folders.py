"""The folders' parts, built from the store's database."""

from lamplighter.adapters import SystemIds
from lamplighter.adapters.sqlite import SqliteFolderStore
from lamplighter.app.link.folders import FolderParts
from lamplighter.app.link.own_parts import WireSources


def wire_folders(sources: WireSources) -> FolderParts:
    """Give the folders' parts, in the service and in the reader alike.

    A new folder's id comes from the service's own source of ids. The
    reader makes no folder, since it refuses every act, so it is given a
    source of its own that nothing calls.
    """
    service = sources.service
    ids = SystemIds() if service is None else service.parts.ids
    return FolderParts(store=SqliteFolderStore(sources.stores.connection), ids=ids)
