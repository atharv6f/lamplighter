"""The rows of an artifact's parts, each held over some of its versions.

A row holds from the version in `since` until the one in `until`, which is
empty while it still holds. So a change of one part ends one row and
begins another, and an earlier version is read by asking which rows held
then.
"""

import sqlite3
from dataclasses import dataclass, field

from lamplighter.adapters.sqlite.artifact_words import hide_words, show_words
from lamplighter.ports import (
    ROW,
    TAB,
)


@dataclass(frozen=True, slots=True)
class Layout:
    """Where a part is and how it is shown. `settings` is saved JSON."""

    kind: str
    parent: str | None
    place: str
    name: str
    settings: str


@dataclass(frozen=True, slots=True)
class Contents:
    """What a part holds. `body` is saved JSON and `words` the text to search.

    Two with one body are equal. Words can change under a version that is
    long past, such as when a column gets a new name, and it is no change
    of what the part held.
    """

    body: str
    words: str = field(compare=False)


@dataclass(frozen=True, slots=True)
class LayoutRow:
    """A layout, the version it began at, and how it ended."""

    layout: Layout
    since: int
    until: int | None
    went_with: str | None


_LAYOUT = "SELECT kind, parent, place, name, settings, since, until, went_with"
_OF_PART = " WHERE artifact_id = ? AND part_id = ?"
_AT = " AND since <= ? AND (until IS NULL OR until > ?)"


class PartRows:
    """The parts of one artifact, read and written inside one save's transaction.

    `version` is the version the save makes. A part written twice by one
    save keeps one row for it, and a part put back as it was keeps the row
    it had, so a save that changes nothing leaves no row.
    """

    def __init__(
        self, connection: sqlite3.Connection, artifact_id: str, version: int
    ) -> None:
        self.connection = connection
        self.artifact_id = artifact_id
        self.version = version

    def layout(self, part_id: str) -> Layout | None:
        """Give the part's layout as it is now, or None when it is not there."""
        return self._layout(part_id, " AND until IS NULL", ())

    def layout_at(self, part_id: str, version: int) -> Layout | None:
        """Give the part's layout as it was at a version."""
        return self._layout(part_id, _AT, (version, version))

    def newest_layout(self, part_id: str) -> LayoutRow | None:
        """Give the newest row of a part, also of one that is gone."""
        row = self.connection.execute(
            f"{_LAYOUT} FROM artifact_layouts{_OF_PART} ORDER BY since DESC LIMIT 1",
            (self.artifact_id, part_id),
        ).fetchone()
        return None if row is None else LayoutRow(Layout(*row[:5]), *row[5:])

    def contents(self, part_id: str) -> Contents | None:
        """Give what the part holds now, or None when it is not there."""
        return self._contents(part_id, " AND until IS NULL", ())

    def contents_at(self, part_id: str, version: int) -> Contents | None:
        """Give what the part held at a version."""
        return self._contents(part_id, _AT, (version, version))

    def newest_contents(self, part_id: str) -> Contents | None:
        """Give what the part held last, also when it is gone."""
        return self._contents(part_id, " ORDER BY since DESC LIMIT 1", ())

    def layout_changed_since(self, part_id: str, version: int) -> bool:
        """Say whether an earlier save changed the part's layout after `version`."""
        return self._changed_since("artifact_layouts", part_id, version)

    def contents_changed_since(self, part_id: str, version: int) -> bool:
        """Say whether an earlier save changed what the part holds after `version`."""
        return self._changed_since("artifact_contents", part_id, version)

    def write_layout(self, part_id: str, layout: Layout) -> None:
        """Put the part where `layout` says."""
        if self.layout(part_id) == layout:
            return
        self._end_layout(part_id, None)
        # The save may have ended the row that says the same: it goes on.
        if self._layout(part_id, " AND until = ?", (self.version,)) != layout:
            self._begin_layout(part_id, layout)
            return
        self._run(
            "UPDATE artifact_layouts SET until = NULL, went_with = NULL"
            f"{_OF_PART} AND until = ?",
            (self.artifact_id, part_id, self.version),
        )

    def add(self, part_id: str, layout: Layout, contents: Contents) -> None:
        """Begin a part whose id was never used."""
        self._begin_layout(part_id, layout)
        self._begin_contents(part_id, contents)

    def _begin_layout(self, part_id: str, layout: Layout) -> None:
        self._run(
            "INSERT INTO artifact_layouts (artifact_id, part_id, since, kind,"
            " parent, place, name, settings) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                self.artifact_id,
                part_id,
                self.version,
                layout.kind,
                layout.parent,
                layout.place,
                layout.name,
                layout.settings,
            ),
        )

    def write_contents(self, part_id: str, contents: Contents) -> None:
        """Make the part hold `contents`."""
        now = self.contents(part_id)
        if now is None or now.body != contents.body:
            self._end_contents(part_id)
            if not self._went_on(part_id, contents):
                self._begin_contents(part_id, contents)
        elif now.words != contents.words:
            self.write_words(part_id, contents.words)

    def has_body_over(self, max_bytes: int) -> bool:
        """Say whether the save wrote a body of more than `max_bytes`."""
        found = self.connection.execute(
            "SELECT 1 FROM artifact_contents WHERE artifact_id = ? AND since = ?"
            " AND length(CAST(body AS BLOB)) > ? LIMIT 1",
            (self.artifact_id, self.version, max_bytes),
        ).fetchone()
        return found is not None

    def write_words(self, part_id: str, words: str) -> None:
        """Change only the text a search looks in: it is no change of the part."""
        contents_id, _ = self._shown(part_id)
        self._hide(part_id)
        self._run(
            "UPDATE artifact_contents SET words = ? WHERE contents_id = ?",
            (words, contents_id),
        )
        show_words(self.connection, contents_id, words)

    def end(self, part_id: str, went_with: str | None) -> None:
        """Take the one part out. `went_with` is the part it went along with."""
        self._end_layout(part_id, went_with)
        self._end_contents(part_id)

    def children(self, part_id: str | None) -> tuple[str, ...]:
        """Give the parts right under a part, or at the top, in order."""
        return self._ids(
            "SELECT part_id FROM artifact_layouts WHERE artifact_id = ?"
            " AND parent IS ? AND until IS NULL ORDER BY place",
            (self.artifact_id, part_id),
        )

    def in_no_tab(self) -> tuple[str, ...]:
        """Give the parts at the top beside a tab that are none themselves."""
        if not self._holds_two_kinds_at_the_top():
            return ()
        return self._ids(
            "SELECT part_id FROM artifact_layouts WHERE artifact_id = ?"
            " AND parent IS NULL AND until IS NULL AND kind != ?",
            (self.artifact_id, TAB),
        )

    def _holds_two_kinds_at_the_top(self) -> bool:
        """Say whether tabs and other parts are both at the top now."""
        # Before this save all at the top were tabs or none was. So one of those it
        # left alone speaks for the rest, and a long artifact isn't gone through.
        found = self.connection.execute(
            "SELECT kind = ?1 FROM artifact_layouts INDEXED BY artifact_layouts_since"
            " WHERE artifact_id = ?2 AND since = ?3 AND until IS NULL"
            " AND parent IS NULL UNION SELECT * FROM (SELECT kind = ?1"
            " FROM artifact_layouts INDEXED BY artifact_layouts_order"
            " WHERE artifact_id = ?2 AND parent IS NULL AND until IS NULL"
            " AND since < ?3 ORDER BY place LIMIT 1)",
            (TAB, self.artifact_id, self.version),
        ).fetchall()
        return len(found) > 1

    def under(self, part_id: str) -> tuple[str, ...]:
        """Give the part and all that is under it now."""
        # CROSS JOIN tells SQLite to go from each part down. By itself it
        # may read every part of the artifact for each one.
        return self._ids(
            "WITH RECURSIVE tree (part_id) AS (VALUES (?) UNION"
            " SELECT l.part_id FROM tree AS t CROSS JOIN artifact_layouts AS l"
            " ON l.artifact_id = ? AND l.parent = t.part_id AND l.until IS NULL)"
            " SELECT part_id FROM tree",
            (part_id, self.artifact_id),
        )

    def went_along(self, part_id: str, version: int) -> tuple[str, ...]:
        """Give the rows right under a part that went with it in a version."""
        return self._ids(
            "SELECT part_id FROM artifact_layouts WHERE artifact_id = ?"
            " AND until = ? AND parent = ? AND went_with IS NOT NULL AND kind = ?"
            " ORDER BY place",
            (self.artifact_id, version, part_id, ROW),
        )

    def next_place(self, parent: str | None, place: str | None) -> str | None:
        """Give the first place taken after `place` in `parent`. None is its start."""
        return self._place("min", ">", parent, place)

    def place_before(self, parent: str | None, place: str | None) -> str | None:
        """Give the last place taken before `place` in `parent`. None is its end."""
        return self._place("max", "<", parent, place)

    def changed_after(self, version: int) -> tuple[str, ...]:
        """Give the parts with any row that began or ended after a version."""
        return self._touched(">", version)

    def changed_in(self, version: int) -> tuple[str, ...]:
        """Give the parts with any row that began or ended in a version."""
        return self._touched("=", version)

    def _place(
        self, order: str, sign: str, parent: str | None, place: str | None
    ) -> str | None:
        beyond = "" if place is None else f" AND place {sign} ?"
        (found,) = self.connection.execute(
            f"SELECT {order}(place) FROM artifact_layouts WHERE artifact_id = ?"
            f" AND parent IS ? AND until IS NULL{beyond}",
            (self.artifact_id, parent, *(() if place is None else (place,))),
        ).fetchone()
        return found

    def _touched(self, sign: str, version: int) -> tuple[str, ...]:
        # Each half is one search of an index, so a long artifact with few
        # changes is not read whole.
        halves = " UNION ".join(
            f"SELECT part_id FROM {table} WHERE artifact_id = ? AND {end} {sign} ?"
            for table in ("artifact_layouts", "artifact_contents")
            for end in ("since", "until")
        )
        return self._ids(f"{halves} ORDER BY part_id", (self.artifact_id, version) * 4)

    def _changed_since(self, table: str, part_id: str, version: int) -> bool:
        # What this save itself wrote or ended is not another writer's.
        found = self.connection.execute(
            f"SELECT 1 FROM {table}{_OF_PART} AND (since > ? AND since < ?"
            " OR until > ? AND until < ?) LIMIT 1",
            (self.artifact_id, part_id, *(version, self.version) * 2),
        ).fetchone()
        return found is not None

    def _layout(
        self, part_id: str, which: str, values: tuple[int, ...]
    ) -> Layout | None:
        row = self.connection.execute(
            "SELECT kind, parent, place, name, settings FROM artifact_layouts"
            f"{_OF_PART}{which}",
            (self.artifact_id, part_id, *values),
        ).fetchone()
        return None if row is None else Layout(*row)

    def _contents(
        self, part_id: str, which: str, values: tuple[int, ...]
    ) -> Contents | None:
        row = self.connection.execute(
            f"SELECT body, words FROM artifact_contents{_OF_PART}{which}",
            (self.artifact_id, part_id, *values),
        ).fetchone()
        return None if row is None else Contents(*row)

    def _end_layout(self, part_id: str, went_with: str | None) -> None:
        begun_here = (self.artifact_id, part_id, self.version)
        self._run(f"DELETE FROM artifact_layouts{_OF_PART} AND since = ?", begun_here)
        self._run(
            f"UPDATE artifact_layouts SET until = ?, went_with = ?{_OF_PART}"
            " AND (until IS NULL OR until = ?)",
            (self.version, went_with, *begun_here),
        )

    def _end_contents(self, part_id: str) -> None:
        self._hide(part_id)
        begun_here = (self.artifact_id, part_id, self.version)
        self._run(f"DELETE FROM artifact_contents{_OF_PART} AND since = ?", begun_here)
        self._run(
            f"UPDATE artifact_contents SET until = ?{_OF_PART} AND until IS NULL",
            (self.version, self.artifact_id, part_id),
        )

    def _went_on(self, part_id: str, contents: Contents) -> bool:
        # The save may have ended the row that says the same: it goes on.
        ended = self._contents(part_id, " AND until = ?", (self.version,))
        if ended is None or ended.body != contents.body:
            return False
        self._run(
            f"UPDATE artifact_contents SET until = NULL, words = ?{_OF_PART}"
            " AND until = ?",
            (contents.words, self.artifact_id, part_id, self.version),
        )
        show_words(self.connection, *self._shown(part_id))
        return True

    def _begin_contents(self, part_id: str, contents: Contents) -> None:
        begun = self.connection.execute(
            "INSERT INTO artifact_contents (artifact_id, part_id, since, body, words)"
            " VALUES (?, ?, ?, ?, ?) RETURNING contents_id",
            (self.artifact_id, part_id, self.version, contents.body, contents.words),
        ).fetchone()
        show_words(self.connection, begun[0], contents.words)

    def _hide(self, part_id: str) -> None:
        row = self._shown_or_none(part_id)
        if row is not None:
            hide_words(self.connection, *row)

    def _shown(self, part_id: str) -> tuple[int, str]:
        row = self._shown_or_none(part_id)
        if row is None:
            raise RuntimeError(f"the part {part_id} holds nothing now")
        return row

    def _shown_or_none(self, part_id: str) -> tuple[int, str] | None:
        return self.connection.execute(
            f"SELECT contents_id, words FROM artifact_contents{_OF_PART}"
            " AND until IS NULL",
            (self.artifact_id, part_id),
        ).fetchone()

    def _ids(self, sql: str, values: tuple[object, ...]) -> tuple[str, ...]:
        return tuple(part for (part,) in self.connection.execute(sql, values))

    def _run(self, sql: str, values: tuple[object, ...]) -> None:
        self.connection.execute(sql, values)
