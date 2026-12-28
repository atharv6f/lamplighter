"""Made-up places for traces, and a list of folders, for tests."""

import hashlib
from collections.abc import Mapping

from lamplighter.ports import Failure, FolderRow, TracePlace

PLACE = TracePlace(chat_id="sess-a", title="A made-up chat", folder="Made-up folder")
OTHER_PLACE = TracePlace(chat_id="sess-b", title="Another chat", folder="Chats")


class ListedFolders:
    """The folders a test lists, by id. Satisfies FolderStore.

    `names` may change while it is used, as folders are renamed.
    """

    def __init__(self, names: Mapping[str, str] | None = None) -> None:
        self.names = dict(names or {})
        self.down: Failure | None = None

    async def all(self) -> tuple[FolderRow, ...] | Failure:
        if self.down is not None:
            return self.down
        return tuple(
            FolderRow(folder_id=key, name=name, created_at="2026-12-24T08:00:00.000Z")
            for key, name in self.names.items()
        )

    async def filed(self) -> Mapping[str, str] | Failure:
        raise AssertionError("a chat's own events say which folder it is in")


def shown_name(title: str, chat_id: str, project: str | None = None) -> str:
    """Give the name a chat's session has in Phoenix, worked out here once more."""
    there = chat_id if project is None else f"{project}/{chat_id}"
    return f"{title} ({hashlib.sha256(there.encode()).hexdigest()[:8]})"
