"""The port that reads the folders of this Mac you opened to Lamplighter."""

from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure

type FolderAccess = Literal["read", "change"]


@dataclass(frozen=True, slots=True)
class DiskFolder:
    """One folder on the disk that the file tools may use beside the work folder.

    `path` is the folder's real path, with no link in it. `access` says
    whether files there may only be read, or changed too.
    """

    path: str
    access: FolderAccess
    opened_at: str
    v: int = 1


class DiskFolderStore(Protocol):
    """Reads the folders you opened. They are written only by the act store.

    So a folder is opened and closed by an act of yours, and never by a tool.
    Callers can rely on this:
    - `all` gives each folder once, by its path.
    - An expected failure is returned, never raised.
    """

    async def all(self) -> tuple[DiskFolder, ...] | Failure:
        """Give every folder you opened, by its path."""
        ...
