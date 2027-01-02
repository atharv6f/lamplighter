"""Puts a deleted thing's rows aside in SQLite, brings them back, and empties them.

A deleted thing's rows leave their own tables, so no query of those tables
has to know that a thing can be deleted. `deleted_rows` keeps each one whole,
and `deleted_things` says what was deleted and when. The three writers here
run inside the caller's transaction.
"""

import re
import sqlite3
from collections.abc import Sequence
from typing import cast

from lamplighter.adapters.sqlite.errors import damaged
from lamplighter.adapters.sqlite.tables import TABLES, Table, ids_of
from lamplighter.adapters.sqlite.transaction import read
from lamplighter.ports import (
    DeletedThing,
    Failure,
    ThingKind,
    ThingName,
    read_saved_json,
    saved_json,
    standing_from_json,
    standing_json,
    without_words_of,
)

_SOURCE = "DeletedStore/sqlite"
_COLUMNS = "kind, thing_id, title, kept_here, deleted_at, emptied_at, kept"

# A row put back into one of these gives way to one made in the meantime: a
# conversation has moved on to another session, or a message arrived again.
_GIVES_WAY = frozenset({"conversations", "inbox"})

# A blob's hash wherever it stands in saved JSON.
HEX_RUN = re.compile(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")


class SqliteDeletedStore:
    """Reads the deleted things. Satisfies DeletedStore."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read through `connection`."""
        self._connection = connection

    async def get(self, name: ThingName) -> DeletedThing | None | Failure:
        """Give the deleted thing with this name, or None."""
        found = self._things("kind = ? AND thing_id = ?", (name.kind, name.id))
        if isinstance(found, Failure):
            return found
        return found[0] if found else None

    async def kept(self) -> tuple[DeletedThing, ...] | Failure:
        """Give what can be brought back, the newest first."""
        return self._things("emptied_at IS NULL", ())

    async def blobs_of(self, name: ThingName) -> frozenset[str] | Failure:
        """Give the hashes in the kept rows of a deleted thing."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(
                "SELECT row FROM deleted_rows WHERE kind = ? AND thing_id = ?",
                (name.kind, name.id),
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        return frozenset(found for (text,) in rows for found in HEX_RUN.findall(text))

    def _things(
        self, condition: str, values: tuple[str, ...]
    ) -> tuple[DeletedThing, ...] | Failure:
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(
                f"SELECT {_COLUMNS} FROM deleted_things WHERE {condition}"
                " ORDER BY deleted_at DESC, kind, thing_id",
                values,
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        try:
            return tuple(map(_thing_of, rows))
        except ValueError:
            return damaged("A deleted thing does not fit.", _SOURCE)


def is_deleted(c: sqlite3.Connection, name: ThingName) -> bool:
    """Say whether the thing was deleted and not brought back, emptied or not.

    A helper is deleted when the chat it went with is.
    """
    found = c.execute(
        "SELECT 1 FROM deleted_things WHERE kind = :kind AND (thing_id = :id"
        " OR EXISTS (SELECT 1 FROM json_each(kept, '$.helpers') WHERE value = :id))",
        {"kind": name.kind, "id": name.id},
    ).fetchone()
    return found is not None


def set_aside(
    c: sqlite3.Connection, thing: DeletedThing, helpers: Sequence[str] = ()
) -> None:
    """Move every row of the thing out of its table, and save that it was deleted.

    The rows of a chat's `helpers` are kept as the chat's own, so whatever
    is done to the chat later is done to them. Their ids stand in `kept`, so
    that nothing is saved for one of them while the chat is deleted.

    A skill made again by hand under a deleted one's name can be deleted
    again. The newest is the one kept, so what was kept before goes.
    """
    name = thing.name
    kept = {**thing.kept, "helpers": list(helpers)} if helpers else thing.kept
    _drop_rows(c, name)
    c.execute(
        f"INSERT OR REPLACE INTO deleted_things ({_COLUMNS}, v)"
        " VALUES (?, ?, ?, ?, ?, NULL, ?, 1)",
        (
            name.kind,
            name.id,
            thing.title,
            int(thing.kept_here),
            thing.at,
            saved_json(kept),
        ),
    )
    for ids in map(ids_of, (name.id, *helpers)):
        for table in TABLES:
            condition = table.rows_of.get(name.kind)
            if condition is None:
                continue
            _keep_rows(c, name, table, condition, ids)
            c.execute(f"DELETE FROM {table.name} WHERE {condition}", ids)


def restore(c: sqlite3.Connection, name: ThingName) -> Failure | None:
    """Put every kept row back as it was. The thing is no longer deleted."""
    if not _is_kept(c, name):
        return _not_kept(name)
    kept = c.execute(
        "SELECT from_table, row FROM deleted_rows WHERE kind = ? AND thing_id = ?"
        " ORDER BY row_id",
        (name.kind, name.id),
    ).fetchall()
    for table, text in kept:
        row = cast(dict[str, object], read_saved_json(text))
        names, places = ", ".join(row), ", ".join("?" * len(row))
        way = " ON CONFLICT DO NOTHING" if table in _GIVES_WAY else ""
        c.execute(
            f"INSERT INTO {table} ({names}) VALUES ({places}){way}",
            tuple(row.values()),
        )
    _drop_rows(c, name)
    c.execute(
        "DELETE FROM deleted_things WHERE kind = ? AND thing_id = ?",
        (name.kind, name.id),
    )
    return None


def empty(c: sqlite3.Connection, name: ThingName, at: str) -> Failure | None:
    """Remove for good all that was kept of the thing, except that it was there.

    The ids of a chat's helpers stay, as its own does.
    """
    if not _is_kept(c, name):
        return _not_kept(name)
    if name.kind == "chat":
        _forget_checks_of(c, name)
        _forget_in_jobs(c, name.id)
    _drop_rows(c, name)
    c.execute(
        "UPDATE deleted_things SET title = NULL, emptied_at = ?,"
        " kept = CASE WHEN json_type(kept, '$.helpers') IS NULL THEN '{}'"
        " ELSE json_object('helpers', json_extract(kept, '$.helpers')) END"
        " WHERE kind = ? AND thing_id = ?",
        (at, name.kind, name.id),
    )
    return None


def _forget_checks_of(c: sqlite3.Connection, chat: ThingName) -> None:
    # A check goes with its chat, and each line of its changes holds its setup,
    # which was written from what the chat said.
    c.execute(
        "UPDATE changes SET was = NULL, became = NULL WHERE kind = 'job'"
        " AND thing_id IN (SELECT row ->> '$.job_id' FROM deleted_rows"
        " WHERE kind = ? AND thing_id = ? AND from_table = 'jobs')",
        (chat.kind, chat.id),
    )


def _forget_in_jobs(c: sqlite3.Connection, session_id: str) -> None:
    # Where a job stands is in its run's own words, so they go with the chat.
    rows = c.execute(
        "SELECT job_id, standing FROM jobs WHERE instr(standing, ?)", (session_id,)
    ).fetchall()
    for job_id, text in rows:
        left = without_words_of(standing_from_json(text), session_id)
        saved = None if left is None else standing_json(left)
        c.execute("UPDATE jobs SET standing = ? WHERE job_id = ?", (saved, job_id))


def _keep_rows(
    c: sqlite3.Connection,
    name: ThingName,
    table: Table,
    condition: str,
    ids: dict[str, str],
) -> None:
    # A column's own JSON is kept as the text it is, so it comes back byte
    # for byte and an event's hash still fits it.
    cursor = c.execute(
        f"SELECT * FROM {table.name} WHERE {condition} ORDER BY {table.in_order}", ids
    )
    columns = [description[0] for description in cursor.description]
    c.executemany(
        "INSERT INTO deleted_rows (kind, thing_id, from_table, row)"
        " VALUES (?, ?, ?, ?)",
        [
            (
                name.kind,
                name.id,
                table.name,
                saved_json(dict(zip(columns, row, strict=True))),
            )
            for row in cursor.fetchall()
        ],
    )


def _is_kept(c: sqlite3.Connection, name: ThingName) -> bool:
    found = c.execute(
        "SELECT 1 FROM deleted_things"
        " WHERE kind = ? AND thing_id = ? AND emptied_at IS NULL",
        (name.kind, name.id),
    ).fetchone()
    return found is not None


def _drop_rows(c: sqlite3.Connection, name: ThingName) -> None:
    c.execute(
        "DELETE FROM deleted_rows WHERE kind = ? AND thing_id = ?",
        (name.kind, name.id),
    )


def _thing_of(
    row: tuple[str, str, str | None, int, str, str | None, str],
) -> DeletedThing:
    kind, thing_id, title, kept_here, at, emptied_at, kept = row
    fields = read_saved_json(kept)
    if not isinstance(fields, dict):
        raise ValueError("what is kept of a thing is an object")
    return DeletedThing(
        name=ThingName(cast(ThingKind, kind), thing_id),
        title=title,
        kept_here=bool(kept_here),
        at=at,
        emptied_at=emptied_at,
        kept=fields,
    )


def _not_kept(name: ThingName) -> Failure:
    return Failure(
        kind="conflict",
        effect="none",
        message=f"The {name.kind} {name.id} isn't kept.",
        source=_SOURCE,
        detail={"check": "kept_aside"},
    )
