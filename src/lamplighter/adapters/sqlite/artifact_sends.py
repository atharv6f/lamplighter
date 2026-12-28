"""The copies of artifacts that were sent out, kept in SQLite."""

import json
import sqlite3
from typing import Any

from lamplighter.adapters.sqlite.transaction import read
from lamplighter.ports import ArtifactSend, Failure, handed_file, saved_json

_SOURCE = "ArtifactSends/sqlite"
_COLUMNS = "send_id, artifact_id, version, place, made_at, session_id, file, v"


class SqliteArtifactSends:
    """Reads the table `artifact_sends`. Satisfies ArtifactSends."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read through `connection`."""
        self._connection = connection

    async def of(self, artifact_id: str) -> tuple[ArtifactSend, ...] | Failure:
        """Give the artifact's copies, the newest first."""
        return self._found("artifact_id", artifact_id)

    async def get(self, send_id: str) -> ArtifactSend | None | Failure:
        """Give the copy with this id."""
        found = self._found("send_id", send_id)
        return found if isinstance(found, Failure) else next(iter(found), None)

    def _found(self, column: str, value: str) -> tuple[ArtifactSend, ...] | Failure:
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(
                f"SELECT {_COLUMNS} FROM artifact_sends WHERE {column} = ?"
                " ORDER BY send_no DESC",
                (value,),
            ).fetchall(),
        )
        return rows if isinstance(rows, Failure) else tuple(map(_send, rows))


def add_artifact_send(connection: sqlite3.Connection, send: ArtifactSend) -> None:
    """Add the copy inside the caller's transaction."""
    connection.execute(
        f"INSERT INTO artifact_sends ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            send.send_id,
            send.artifact_id,
            send.version,
            send.place,
            send.made_at,
            send.session_id,
            None if send.file is None else saved_json(send.file.argument),
            send.v,
        ),
    )


def _send(row: tuple[Any, ...]) -> ArtifactSend:
    file = None if row[6] is None else handed_file(json.loads(row[6]))
    return ArtifactSend(*row[:6], file=file, v=row[7])
