"""The links between saved things, in SQLite."""

import sqlite3
from typing import cast

from lamplighter.adapters.sqlite.transaction import read
from lamplighter.ports import (
    Failure,
    HowLinked,
    LinksSet,
    ThingKind,
    ThingLink,
    ThingName,
)

_SOURCE = "LinkStore/sqlite"

_COLUMNS = (
    "from_kind, from_id, from_part, how, to_kind, to_id, to_part, to_at, saved_at"
)


class SqliteLinkStore:
    """Reads the `links` table. Satisfies LinkStore."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read through `connection`."""
        self._connection = connection

    async def linked_to(self, thing: ThingName) -> tuple[ThingLink, ...] | Failure:
        """Give every link that leads to the thing."""
        return self._links("to_kind = ? AND to_id = ?", thing)

    async def linked_from(self, thing: ThingName) -> tuple[ThingLink, ...] | Failure:
        """Give every link that leads from the thing."""
        return self._links("from_kind = ? AND from_id = ? AND from_part IS NULL", thing)

    def _links(self, where: str, thing: ThingName) -> tuple[ThingLink, ...] | Failure:
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(
                f"SELECT {_COLUMNS} FROM links WHERE {where} ORDER BY link_id",
                (thing.kind, thing.id),
            ).fetchall(),
        )
        return rows if isinstance(rows, Failure) else tuple(map(_link_of, rows))


def set_links(connection: sqlite3.Connection, links: LinksSet) -> None:
    """Save the links in place of the ones there were, in the caller's transaction.

    Every writer of this table in this package uses it.
    """
    source = links.source
    connection.execute(
        "DELETE FROM links WHERE from_kind = ? AND from_id = ? AND from_part IS ?"
        " AND how = ?",
        (source.kind, source.id, source.part, links.how),
    )
    connection.executemany(
        f"INSERT INTO links ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                source.kind,
                source.id,
                source.part,
                links.how,
                target.kind,
                target.id,
                target.part,
                target.at,
                links.at,
            )
            for target in links.targets
        ],
    )


def _link_of(
    row: tuple[str, str, str | None, str, str, str, str | None, int | None, str],
) -> ThingLink:
    from_kind, from_id, from_part, how, to_kind, to_id, to_part, to_at, saved_at = row
    return ThingLink(
        source=ThingName(cast(ThingKind, from_kind), from_id, from_part),
        how=cast(HowLinked, how),
        target=ThingName(cast(ThingKind, to_kind), to_id, to_part, to_at),
        at=saved_at,
    )
