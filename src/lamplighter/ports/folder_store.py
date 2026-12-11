"""The port that reads the folders your chats are filed in."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure


@dataclass(frozen=True, slots=True)
class FolderRow:
    """One folder of chats: its id, its name and when it was made."""

    folder_id: str
    name: str
    created_at: str
    v: int = 1


class FolderStore(Protocol):
    """Reads the folders. They are written only by the act store, with an act.

    Callers can rely on this:
    - `all` gives every folder, oldest first, then by id.
    - An expected failure is returned, never raised.
    """

    async def all(self) -> tuple[FolderRow, ...] | Failure:
        """Give every folder, oldest first."""
        ...
