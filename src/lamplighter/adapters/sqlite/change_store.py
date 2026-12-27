"""What changed of each saved thing and who changed it, in SQLite."""

import sqlite3
from collections.abc import Sequence
from typing import cast

from lamplighter.adapters.sqlite.errors import damaged
from lamplighter.adapters.sqlite.transaction import read
from lamplighter.ports import (
    ChangeWord,
    Failure,
    JsonObject,
    ThingChange,
    ThingName,
    by_from_json,
    by_json,
    read_saved_json,
    saved_json,
)

_SOURCE = "ChangeStore/sqlite"


class SqliteChangeStore:
    """Reads the `changes` table. Satisfies ChangeStore."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read through `connection`."""
        self._connection = connection

    async def of(self, thing: ThingName) -> tuple[ThingChange, ...] | Failure:
        """Give every change of the thing, oldest first."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(
                "SELECT what, made_at, made_by, was, became, at_version FROM changes"
                " WHERE kind = ? AND thing_id = ? ORDER BY change_id",
                (thing.kind, thing.id),
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        try:
            return tuple(_change_of(thing, row) for row in rows)
        except ValueError:
            return damaged(f"A change of {thing.id} does not fit.", _SOURCE)


def insert_changes(
    connection: sqlite3.Connection, changes: Sequence[ThingChange]
) -> None:
    """Save each change, in the transaction that makes it.

    A thing deleted here leaves nothing of what it said, as its name, so its
    changes keep only what was done, when and by whom. Every writer of this
    table in this package uses it.
    """
    connection.executemany(
        "INSERT INTO changes (kind, thing_id, what, made_at, made_by, was, became,"
        " at_version, v) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)",
        [
            (
                change.thing.kind,
                change.thing.id,
                change.what,
                change.at,
                saved_json(by_json(change.by)),
                None if change.before is None else saved_json(change.before),
                None if change.after is None else saved_json(change.after),
                change.thing.at,
            )
            for change in changes
        ],
    )
    connection.executemany(
        "UPDATE changes SET was = NULL, became = NULL WHERE kind = ? AND thing_id = ?",
        [
            (change.thing.kind, change.thing.id)
            for change in changes
            if change.what == "deleted"
        ],
    )


def _change_of(
    thing: ThingName, row: tuple[str, str, str, str | None, str | None, int | None]
) -> ThingChange:
    what, at, by, before, after, version = row
    return ThingChange(
        thing=ThingName(thing.kind, thing.id, at=version),
        what=cast(ChangeWord, what),
        at=at,
        by=by_from_json(read_saved_json(by)),
        before=_fields(before),
        after=_fields(after),
    )


def _fields(text: str | None) -> JsonObject | None:
    if text is None:
        return None
    fields = read_saved_json(text)
    if not isinstance(fields, dict):
        raise ValueError("the fields of a change are an object")
    return fields
