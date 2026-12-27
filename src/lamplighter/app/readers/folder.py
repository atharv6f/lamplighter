"""Reads what a folder of chats is."""

from dataclasses import dataclass

from lamplighter.core import Deleted, Thing
from lamplighter.ports import ChangeStore, Failure, FolderStore, ThingName


@dataclass(frozen=True)
class FolderReader:
    """Reads the folders. A folder is never private: you alone file chats in one."""

    store: FolderStore
    changes: ChangeStore

    async def __call__(self, name: ThingName) -> Thing | Deleted | None | Failure:
        """Give the folder, titled by the name you gave it."""
        folders = await self.store.all()
        if isinstance(folders, Failure):
            return folders
        for folder in folders:
            if folder.folder_id == name.id:
                return Thing(name, folder.name, False, False, None)
        changes = await self.changes.of(name)
        if isinstance(changes, Failure):
            return changes
        gone = bool(changes) and changes[-1].what == "deleted"
        return Deleted(name, private=False) if gone else None
