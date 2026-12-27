"""The opened folders' own part, built from the store's database."""

from lamplighter.adapters.sqlite import SqliteDiskFolderStore
from lamplighter.app.link.disk_folders import DiskFolderParts
from lamplighter.app.link.own_parts import WireSources


def wire_disk_folders(sources: WireSources) -> DiskFolderParts:
    """Give the store of the folders you opened, in the service and the reader alike."""
    return DiskFolderParts(store=SqliteDiskFolderStore(sources.stores.connection))
