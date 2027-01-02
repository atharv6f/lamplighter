"""Reads what a folder of chats is."""

from dataclasses import dataclass

from lamplighter.app.readers.gone import gone
from lamplighter.core import Deleted, Thing
from lamplighter.ports import DeletedStore, Failure, FolderStore, ThingName


@dataclass(frozen=True)
class FolderReader:
    """Reads the folders. A folder is never kept here: you alone file chats in one."""

    store: FolderStore
    deleted: DeletedStore

    async def __call__(self, name: ThingName) -> Thing | Deleted | None | Failure:
        """Give the folder, titled by the name you gave it."""
        folders = await self.store.all()
        if isinstance(folders, Failure):
            return folders
        for folder in folders:
            if folder.folder_id == name.id:
                return Thing(name, folder.name, False, False, None)
        return await gone(self.deleted, name)
