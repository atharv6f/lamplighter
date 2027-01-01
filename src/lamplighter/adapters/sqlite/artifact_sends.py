"""The copies of artifacts that were sent out, kept in SQLite."""

import json
import sqlite3
from typing import Any

from lamplighter.adapters.sqlite.transaction import read
from lamplighter.ports import (
    ArtifactSend,
    Failure,
    SettledFile,
    handed_file,
    saved_json,
)

_SOURCE = "ArtifactSends/sqlite"
_COLUMNS = (
    "send_id, artifact_id, version, place, made_at, session_id, file, settled, tab, v"
)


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
        f"INSERT INTO artifact_sends ({_COLUMNS})"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            send.send_id,
            send.artifact_id,
            send.version,
            send.place,
            send.made_at,
            send.session_id,
            None if send.file is None else saved_json(send.file.argument),
            None if send.settled is None else _settled_text(send.settled),
            send.tab,
            send.v,
        ),
    )


def settle_artifact_send(
    connection: sqlite3.Connection, send_id: str, settled: SettledFile
) -> None:
    """Save what a copy was settled with, inside the caller's transaction."""
    connection.execute(
        "UPDATE artifact_sends SET settled = ? WHERE send_id = ?",
        (_settled_text(settled), send_id),
    )


def _settled_text(settled: SettledFile) -> str:
    return saved_json(
        {
            "file": settled.file.argument,
            "part_ids": settled.part_ids,
            "version": settled.version,
        }
    )


def _send(row: tuple[Any, ...]) -> ArtifactSend:
    file = None if row[6] is None else handed_file(json.loads(row[6]))
    return ArtifactSend(
        *row[:6], file=file, settled=_settled(row[7]), tab=row[8], v=row[9]
    )


def _settled(text: str | None) -> SettledFile | None:
    if text is None:
        return None
    held = json.loads(text)
    file = handed_file(held["file"])
    assert file is not None, "a settled file is saved whole"
    return SettledFile(file, tuple(held["part_ids"]), held["version"])
