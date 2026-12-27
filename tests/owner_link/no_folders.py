"""The folders of the tests' link, which makes none: it offers no act."""

from collections.abc import Mapping

from lamplighter.app.link.folders import FolderParts
from lamplighter.ports import Failure, FolderRow
from tests.loop_kit import Loop
from tests.no_links import NoLinks


class NoFolders:
    """A folder store with no folder and no session filed. Satisfies FolderStore."""

    async def all(self) -> tuple[FolderRow, ...] | Failure:
        """Give no folder."""
        return ()

    async def filed(self) -> Mapping[str, str] | Failure:
        """Give no session filed."""
        return {}


def folder_parts(loop: Loop) -> FolderParts:
    """Give the folders' parts of a link with no folder, with the loop's ids."""
    return FolderParts(store=NoFolders(), links=NoLinks(), ids=loop.ids)
