"""The folders of this Mac you opened to Lamplighter, read from SQLite."""

import sqlite3
from collections.abc import Sequence

from lamplighter.adapters.sqlite.transaction import read
from lamplighter.ports import DiskFolder, Failure

_SOURCE = "DiskFolderStore/sqlite"


class SqliteDiskFolderStore:
    """Reads the table `disk_folders`. Satisfies DiskFolderStore."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read through `connection`."""
        self._connection = connection

    async def all(self) -> tuple[DiskFolder, ...] | Failure:
        """Give every folder you opened, by its path."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(
                "SELECT path, access, opened_at, v FROM disk_folders ORDER BY path"
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        return tuple(
            DiskFolder(path=path, access=access, opened_at=opened_at, v=v)
            for path, access, opened_at, v in rows
        )


def save_disk_folders(
    connection: sqlite3.Connection,
    opened: Sequence[DiskFolder],
    closed: Sequence[str],
) -> None:
    """Open and close folders inside the caller's transaction.

    A folder opened again takes the access and the time of the newest yes.
    Closing one that is not open changes nothing, since it is then as asked.
    """
    connection.executemany(
        "DELETE FROM disk_folders WHERE path = ?", [(path,) for path in closed]
    )
    connection.executemany(
        "INSERT INTO disk_folders (path, access, opened_at, v) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (path) DO UPDATE SET access = excluded.access,"
        " opened_at = excluded.opened_at, v = excluded.v",
        [(each.path, each.access, each.opened_at, each.v) for each in opened],
    )
