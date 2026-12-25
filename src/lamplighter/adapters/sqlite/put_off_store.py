"""What you put off until later, read from SQLite."""

import sqlite3

from lamplighter.adapters.sqlite.transaction import read
from lamplighter.ports import Failure, PutOffRow

_SOURCE = "PutOffStore/sqlite"


class SqlitePutOffStore:
    """Reads the `put_off` table, which the act store writes. Satisfies PutOffStore."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read through `connection`."""
        self._connection = connection

    async def after(self, now: str) -> tuple[PutOffRow, ...] | Failure:
        """Give each thing still put off at `now`, by its id."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(
                "SELECT entry_id, since, until, v FROM put_off"
                " WHERE until > ? ORDER BY entry_id",
                (now,),
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        return tuple(
            PutOffRow(entry_id=entry_id, since=since, until=until, v=v)
            for entry_id, since, until, v in rows
        )


def save_put_off(
    connection: sqlite3.Connection,
    put_off: tuple[PutOffRow, ...],
    bring_back: tuple[str, ...],
    now: str,
) -> None:
    """Put each row off and bring each id back, inside the caller's transaction.

    Rows whose time has come go too, so the table holds only what is still
    put off.
    """
    connection.execute("DELETE FROM put_off WHERE until <= ?", (now,))
    connection.executemany(
        "DELETE FROM put_off WHERE entry_id = ?", [(entry,) for entry in bring_back]
    )
    connection.executemany(
        "INSERT INTO put_off (entry_id, since, until, v) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (entry_id) DO UPDATE"
        " SET since = excluded.since, until = excluded.until, v = excluded.v",
        [(row.entry_id, row.since, row.until, row.v) for row in put_off],
    )
