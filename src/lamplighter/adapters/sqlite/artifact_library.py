"""Reads artifacts, their earlier versions and what they say, from SQLite."""

import sqlite3
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from lamplighter.adapters.sqlite.artifact_hand import your_hand
from lamplighter.adapters.sqlite.artifact_look_ups import look_ups_of
from lamplighter.adapters.sqlite.artifact_words import questions, questions_apart
from lamplighter.adapters.sqlite.errors import damaged
from lamplighter.adapters.sqlite.transaction import read
from lamplighter.ports import (
    ROW,
    ArtifactAt,
    ArtifactHead,
    ArtifactPart,
    ArtifactVersion,
    Failure,
    FoundArtifact,
    JsonObject,
    Look,
    SavedLookUp,
    YourHand,
    by_from_json,
    check_search,
    from_stored,
    read_saved_json,
)

_SOURCE = "ArtifactLibrary/sqlite"

_HEAD = (
    "a.artifact_id, a.type, a.title, a.kept_here, a.outside, a.version, a.made_at,"
    " a.changed_at, a.deleted_at"
)
# What a list or a search may give: not deleted, and kept here only when asked.
_MAY_GIVE = "a.deleted_at IS NULL AND (? OR a.kept_here = 0)"

_HELD_AT = "{row}.since <= ? AND ({row}.until IS NULL OR {row}.until > ?)"
_PARTS = f"""
SELECT l.part_id, l.kind, l.parent, l.name, l.settings, c.body, l.since, c.since
FROM artifact_layouts AS l LEFT JOIN artifact_contents AS c
  ON c.artifact_id = l.artifact_id AND c.part_id = l.part_id
  AND {_HELD_AT.format(row="c")}
WHERE l.artifact_id = ? AND {_HELD_AT.format(row="l")}
"""

# Whether a version began or ended a row of the layout, which a row of a
# list is no part of, or the look. The indexes are named, since SQLite by
# itself goes through every part of the artifact for each version.
_LAYOUT_CHANGED = """(
  EXISTS (SELECT 1 FROM artifact_layouts AS l INDEXED BY artifact_layouts_since
    WHERE l.artifact_id = s.artifact_id AND l.since = s.version AND l.kind <> ?)
  OR EXISTS (SELECT 1 FROM artifact_layouts AS l INDEXED BY artifact_layouts_until
    WHERE l.artifact_id = s.artifact_id AND l.until = s.version AND l.kind <> ?)
)"""
_LOOK_CHANGED = """EXISTS (SELECT 1 FROM artifact_looks AS k
    WHERE k.artifact_id = s.artifact_id AND k.since = s.version)"""
_PARTS_CHANGED = """(
  EXISTS (SELECT 1 FROM artifact_contents AS p INDEXED BY artifact_contents_since
    WHERE p.artifact_id = s.artifact_id AND p.since = s.version)
  OR EXISTS (SELECT 1 FROM artifact_layouts AS l INDEXED BY artifact_layouts_since
    WHERE l.artifact_id = s.artifact_id AND l.since = s.version)
  OR EXISTS (SELECT 1 FROM artifact_layouts AS l INDEXED BY artifact_layouts_until
    WHERE l.artifact_id = s.artifact_id AND l.until = s.version)
)"""
_VERSIONS = f"""
SELECT s.version, h.made_at, h.made_by, s.line, {_LAYOUT_CHANGED}, {_LOOK_CHANGED},
  {_PARTS_CHANGED},  s.title_changed, h.became
FROM artifact_saves AS s JOIN changes AS h
  ON h.kind = 'artifact' AND h.thing_id = s.artifact_id AND h.at_version = s.version
WHERE s.artifact_id = ? AND s.made_version = 1
  AND h.change_id = (SELECT min(change_id) FROM changes AS e
    WHERE e.kind = 'artifact' AND e.thing_id = s.artifact_id
      AND e.at_version = s.version)
ORDER BY s.version DESC
"""

# A setting's name is compared, and never put in the path of a JSON question.
_WITH_SETTING = f"""
SELECT {_HEAD} FROM artifacts AS a WHERE {_MAY_GIVE} AND EXISTS (
  SELECT 1 FROM artifact_layouts AS l, json_each(l.settings) AS s
  WHERE l.artifact_id = a.artifact_id AND l.until IS NULL
    AND s.key = ? AND s.type = 'text' AND s.value = ?)
ORDER BY a.changed_at DESC, a.artifact_no DESC
"""

_TITLES = f"""
SELECT {_HEAD}, a.artifact_no
FROM artifact_titles AS f JOIN artifacts AS a ON a.artifact_no = f.rowid
WHERE artifact_titles MATCH ? AND {_MAY_GIVE}
ORDER BY a.changed_at DESC, a.artifact_no DESC LIMIT ?
"""
# The first found part of each artifact, by when it was first written.
_WORDS = f"""
SELECT {_HEAD}, min(c.contents_id)
FROM artifact_words AS f
  JOIN artifact_contents AS c ON c.contents_id = f.rowid
  JOIN artifacts AS a ON a.artifact_id = c.artifact_id
WHERE artifact_words MATCH ? {{and_each}} AND {_MAY_GIVE}
GROUP BY a.artifact_no
ORDER BY a.changed_at DESC, a.artifact_no DESC LIMIT ?
"""
_IN_ONE_PART = _WORDS.format(and_each="")
# The artifacts with a word in the title or in any part.
_ANYWHERE = """
SELECT artifact_no FROM (
  SELECT rowid AS artifact_no FROM artifact_titles WHERE artifact_titles MATCH ?
  UNION ALL SELECT held.artifact_no FROM artifact_words
    JOIN artifact_contents AS holds ON holds.contents_id = artifact_words.rowid
    JOIN artifacts AS held ON held.artifact_id = holds.artifact_id
  WHERE artifact_words MATCH ?)
"""
_LINE = """
SELECT c.part_id, snippet(artifact_words, 0, '', '', '…', 16)
FROM artifact_words JOIN artifact_contents AS c
  ON c.contents_id = artifact_words.rowid
WHERE artifact_words MATCH ? AND artifact_words.rowid = ?
"""


def _mark_of_all(c: sqlite3.Connection) -> str:
    # Two saves in one moment have two versions, and a delete makes none.
    counted = c.execute(
        "SELECT count(*), coalesce(sum(version), 0), coalesce(max(changed_at), ''),"
        " count(deleted_at), count(emptied_at) FROM artifacts"
    ).fetchone()
    return " ".join(map(str, counted))


class SqliteArtifactLibrary:
    """Reads the artifacts' tables. Satisfies ArtifactLibrary."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read through `connection`."""
        self._connection = connection

    async def head(self, artifact_id: str) -> ArtifactHead | None | Failure:
        """Give what the artifact is, without its parts."""
        return self._read(lambda c: _head(c, artifact_id))

    async def get(self, artifact_id: str) -> ArtifactAt | None | Failure:
        """Give the artifact as it is now."""
        return self._read(lambda c: _artifact(c, _head(c, artifact_id), None))

    async def get_at(
        self, artifact_id: str, version: int
    ) -> ArtifactAt | None | Failure:
        """Give the artifact as it was at a version."""
        return self._read(lambda c: _artifact(c, _head(c, artifact_id), version))

    async def part_at(
        self, artifact_id: str, version: int, part_id: str
    ) -> ArtifactPart | None | Failure:
        """Give one part as it was at a version, or None when it was not there."""

        def body(c: sqlite3.Connection) -> ArtifactPart | None:
            head = _head(c, artifact_id)
            if head is None or not 1 <= version <= head.version:
                return None
            row = c.execute(
                f"{_PARTS} AND l.part_id = ?",
                (version, version, artifact_id, version, version, part_id),
            ).fetchone()
            return None if row is None else _part_of(row)

        return self._read(body)

    async def mark(self) -> str | Failure:
        """Give the mark of all artifacts together, as they are now."""
        return self._read(_mark_of_all)

    async def versions(self, artifact_id: str) -> tuple[ArtifactVersion, ...] | Failure:
        """Give every version, newest first."""
        return self._read(
            lambda c: tuple(
                _version_of(row)
                for row in c.execute(_VERSIONS, (ROW, ROW, artifact_id))
            )
        )

    async def your_hand(self, artifact_id: str, version: int) -> YourHand | Failure:
        """Give what you wrote and took out yourself, as it was at a version."""
        return self._read(lambda c: your_hand(c, artifact_id, version))

    async def look_ups(self, artifact_id: str) -> tuple[SavedLookUp, ...] | Failure:
        """Give what last filled the tables of a sheet, in order, or none."""
        return self._read(lambda c: look_ups_of(c, artifact_id))

    async def all(self, kept_here: bool) -> tuple[ArtifactHead, ...] | Failure:
        """Give every artifact that is not deleted, newest change first."""
        return self._read(
            lambda c: tuple(
                _head_of(row)
                for row in c.execute(
                    f"SELECT {_HEAD} FROM artifacts AS a WHERE {_MAY_GIVE}"
                    " ORDER BY a.changed_at DESC, a.artifact_no DESC",
                    (kept_here,),
                )
            )
        )

    async def with_setting(
        self, name: str, value: str, kept_here: bool
    ) -> tuple[ArtifactHead, ...] | Failure:
        """Give each with a part whose setting `name` is `value`, newest first."""
        return self._read(
            lambda c: tuple(
                _head_of(row)
                for row in c.execute(_WITH_SETTING, (kept_here, name, value))
            )
        )

    async def deleted(self) -> tuple[ArtifactHead, ...] | Failure:
        """Give every deleted artifact not emptied yet, the newest delete first."""
        return self._read(
            lambda c: tuple(
                _head_of(row)
                for row in c.execute(
                    f"SELECT {_HEAD} FROM artifacts AS a"
                    " WHERE a.deleted_at IS NOT NULL AND a.emptied_at IS NULL"
                    " ORDER BY a.deleted_at DESC, a.artifact_no DESC"
                )
            )
        )

    async def find(
        self, typed: str, limit: int, kept_here: bool
    ) -> tuple[FoundArtifact, ...] | Failure:
        """Give at most `limit` artifacts that hold what was typed."""
        wrong = check_search(typed, limit, _SOURCE)
        if wrong is not None:
            return wrong

        def body(c: sqlite3.Connection) -> tuple[FoundArtifact, ...]:
            found: dict[str, FoundArtifact] = {}
            for each in _found(c, typed, limit, kept_here):
                found.setdefault(each.head.artifact_id, each)
                if len(found) >= limit:
                    break
            return tuple(found.values())

        return () if limit < 1 else self._read(body)

    def _read[T](self, body: Callable[[sqlite3.Connection], T]) -> T | Failure:
        try:
            return read(self._connection, _SOURCE, body)
        except ValueError:
            return damaged("An artifact's row does not fit its record.", _SOURCE)


def _found(
    c: sqlite3.Connection, typed: str, limit: int, kept_here: bool
) -> Iterator[FoundArtifact]:
    # The best answers first, one question at a time, so the slow question
    # after a common word's first letters is asked only when it is needed.
    asked = tuple(questions(typed))
    for question in asked:
        for *head, _ in c.execute(_TITLES, (question, kept_here, limit)).fetchall():
            title = _head_of(head)
            yield FoundArtifact(title, None, title.title)
    for question in asked:
        rows = c.execute(_IN_ONE_PART, (question, kept_here, limit)).fetchall()
        yield from _with_lines(c, question, rows)
    apart = questions_apart(typed)
    if apart:
        yield from _found_apart(c, apart, limit, kept_here)


def _found_apart(
    c: sqlite3.Connection, apart: Sequence[str], limit: int, kept_here: bool
) -> Iterator[FoundArtifact]:
    # A title with every word was found before, so here a part has one at
    # least, and that part is the one to show.
    any_word = " OR ".join(apart)
    every = " INTERSECT ".join([_ANYWHERE] * len(apart))
    # The + makes SQLite work out the artifacts with every word once. By
    # itself it goes over all the found parts again for each of them.
    sql = _WORDS.format(and_each=f"AND +a.artifact_no IN ({every})")
    each = [word for word in apart for _ in ("title", "parts")]
    rows = c.execute(sql, (any_word, *each, kept_here, limit)).fetchall()
    yield from _with_lines(c, any_word, rows)


def _with_lines(
    c: sqlite3.Connection, question: str, rows: Sequence[Sequence[Any]]
) -> Iterator[FoundArtifact]:
    for *head, contents_id in rows:
        part_id, line = c.execute(_LINE, (question, contents_id)).fetchone()
        yield FoundArtifact(_head_of(head), part_id, line)


def _head(c: sqlite3.Connection, artifact_id: str) -> ArtifactHead | None:
    row = c.execute(
        f"SELECT {_HEAD} FROM artifacts AS a WHERE a.artifact_id = ?",
        (artifact_id,),
    ).fetchone()
    return None if row is None else _head_of(row)


def _head_of(row: Sequence[Any]) -> ArtifactHead:
    artifact_id, kind, title, kept_here, outside, version, made_at, changed_at, gone = (
        row
    )
    return ArtifactHead(
        artifact_id=artifact_id,
        type=kind,
        title=title,
        kept_here=bool(kept_here),
        outside=bool(outside),
        version=version,
        made_at=made_at,
        changed_at=changed_at,
        deleted_at=gone,
    )


def _artifact(
    c: sqlite3.Connection, head: ArtifactHead | None, version: int | None
) -> ArtifactAt | None:
    if head is None:
        return None
    at = head.version if version is None else version
    if not 1 <= at <= head.version:
        return None
    look = c.execute(
        "SELECT look FROM artifact_looks AS k WHERE k.artifact_id = ?"
        f" AND {_HELD_AT.format(row='k')}",
        (head.artifact_id, at, at),
    ).fetchone()
    if look is None:
        if _is_emptied(c, head.artifact_id):
            return None
        raise ValueError(f"the artifact has no look at version {at}")
    rows = c.execute(f"{_PARTS} ORDER BY l.place", (at, at, head.artifact_id, at, at))
    parts = _in_reading_order([_part_of(row) for row in rows])
    return ArtifactAt(head, at, from_stored(Look, read_saved_json(look[0])), parts)


def _is_emptied(c: sqlite3.Connection, artifact_id: str) -> bool:
    row = c.execute(
        "SELECT emptied_at FROM artifacts WHERE artifact_id = ?", (artifact_id,)
    ).fetchone()
    return row[0] is not None


def _part_of(row: Sequence[Any]) -> ArtifactPart:
    # Built field by field: a long document has thousands of parts, and the
    # general reader of a record takes most of the time it takes to open.
    part_id, kind, parent, name, settings, body, layout_since, contents_since = row
    if body is None:
        raise ValueError(f"the part {part_id} holds nothing")
    return ArtifactPart(
        part_id=part_id,
        kind=kind,
        parent=parent,
        name=name,
        settings=_object(settings),
        body=_object(body),
        layout_since=layout_since,
        contents_since=contents_since,
    )


def _version_of(row: Sequence[Any]) -> ArtifactVersion:
    version, at, by, line, layout, look, parts, titled, after = row
    noted = _object(after or "{}")
    back_to = noted.get("back_to")
    return ArtifactVersion(
        version=version,
        at=at,
        by=by_from_json(read_saved_json(by)),
        line=line,
        layout=bool(layout or look),
        parts=bool(parts),
        titled=bool(titled),
        back_to=back_to if isinstance(back_to, int) else None,
        undid=noted.get("undid") is True,
    )


def _object(text: str) -> JsonObject:
    value = read_saved_json(text)
    if not isinstance(value, dict):
        raise ValueError("a part's row holds no object")
    return value


def _in_reading_order(parts: Sequence[ArtifactPart]) -> tuple[ArtifactPart, ...]:
    # The rows come by place, which orders the parts under one parent. Each
    # part is followed by those under it.
    under: dict[str | None, list[ArtifactPart]] = {}
    for part in parts:
        under.setdefault(part.parent, []).append(part)
    ordered: list[ArtifactPart] = []
    waiting = list(reversed(under.get(None, [])))
    while waiting:
        part = waiting.pop()
        ordered.append(part)
        waiting.extend(reversed(under.get(part.part_id, [])))
    if len(ordered) != len(parts):
        raise ValueError("a part is under one that is not there")
    return tuple(ordered)
