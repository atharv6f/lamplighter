"""The folders your chats are filed in, read from SQLite."""

import sqlite3
from collections.abc import Mapping

from lamplighter.adapters.sqlite.transaction import read
from lamplighter.ports import Failure, FolderRow

_SOURCE = "FolderStore/sqlite"

_FILED = """
SELECT from_id, to_id FROM links
WHERE from_kind = 'chat' AND how = 'in' AND to_kind = 'folder'
"""


class SqliteFolderStore:
    """Reads the `folders` table, which the act store writes. Satisfies FolderStore."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read through `connection`."""
        self._connection = connection

    async def all(self) -> tuple[FolderRow, ...] | Failure:
        """Give every folder, oldest first, then by id."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(
                "SELECT folder_id, name, created_at, v FROM folders"
                " ORDER BY created_at, folder_id"
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        return tuple(
            FolderRow(folder_id=folder_id, name=name, created_at=created_at, v=v)
            for folder_id, name, created_at, v in rows
        )

    async def filed(self) -> Mapping[str, str] | Failure:
        """Give the folder each filed session is in, by the session's id."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(_FILED).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        return dict(rows)


def save_folders(
    connection: sqlite3.Connection, folders: tuple[FolderRow, ...]
) -> None:
    """Make each checked folder, or rename it, inside the caller's transaction.

    A folder already saved keeps the time it was made. Every writer of this
    table in this package uses it.
    """
    connection.executemany(
        "INSERT INTO folders (folder_id, name, created_at, v) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (folder_id) DO UPDATE SET name = excluded.name",
        [(f.folder_id, f.name, f.created_at, f.v) for f in folders],
    )
