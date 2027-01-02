"""The comments on artifacts, and their lines, in the store's SQLite file."""

import sqlite3
from typing import cast

from lamplighter.adapters.sqlite.artifact_marks import (
    kept_artifact,
    leave_marks,
)
from lamplighter.adapters.sqlite.artifact_rows import PartRows
from lamplighter.adapters.sqlite.change_store import insert_changes
from lamplighter.adapters.sqlite.deleted_things import is_deleted
from lamplighter.adapters.sqlite.errors import damaged
from lamplighter.adapters.sqlite.transaction import Body, read, write
from lamplighter.ports import (
    ArtifactComment,
    Asker,
    ChangedBy,
    Clock,
    CommentLine,
    Failure,
    JsonObject,
    MarkedWords,
    NewComment,
    NewCommentLine,
    ThingChange,
    ThingName,
    by_from_json,
    by_json,
    check_comment,
    check_comment_line,
    from_stored,
    read_saved_json,
    saved_json,
    utc_text,
)

_SOURCE = "ArtifactComments/sqlite"
_COMMENT = (
    "comment_id, artifact_id, part_id, at_version, marked, session_id, written_in_chat"
)
_LINE = "number, at, made_by, state, text, landed_in"
# Each comment beside its first line and its newest one.
_FIRST_LINE = "first"
_NEWEST_LINE = "newest"
_SELECT = f"""
SELECT m.comment_id, m.artifact_id, m.part_id, m.at_version, m.marked, m.session_id,
  m.written_in_chat
FROM artifact_comments AS m
JOIN artifact_comment_lines AS {_FIRST_LINE}
  ON {_FIRST_LINE}.comment_id = m.comment_id AND {_FIRST_LINE}.number = 1
JOIN artifact_comment_lines AS {_NEWEST_LINE}
  ON {_NEWEST_LINE}.comment_id = m.comment_id AND {_NEWEST_LINE}.number = (
    SELECT max(l.number) FROM artifact_comment_lines AS l
    WHERE l.comment_id = m.comment_id
  )"""
_KEPT = """EXISTS (
  SELECT 1 FROM artifacts AS a
  WHERE a.artifact_id = m.artifact_id AND a.deleted_at IS NULL
)"""


class SqliteArtifactComments:
    """Reads and writes the two tables of comments. Satisfies ArtifactComments."""

    def __init__(
        self, connection: sqlite3.Connection, clock: Clock, max_record_bytes: int
    ) -> None:
        """Write through `connection`; `clock` says when each line was written."""
        self._connection = connection
        self._clock = clock
        self._max_record_bytes = max_record_bytes

    async def add(self, comment: NewComment) -> None | Failure:
        """Save a comment and its first line."""
        wrong = check_comment(comment, self._max_record_bytes, _SOURCE)
        if wrong is not None:
            return wrong
        at = utc_text(self._clock.now())
        return self._write(lambda c: _add(c, comment, at))

    async def add_line(
        self, line: NewCommentLine, by: ChangedBy, asker: Asker, outside: bool
    ) -> None | Failure:
        """Add a line that changes nothing in the artifact."""
        wrong = check_comment_line(line, by, self._max_record_bytes, _SOURCE)
        if wrong is not None:
            return wrong
        at = utc_text(self._clock.now())

        def body(c: sqlite3.Connection) -> None | Failure:
            found = c.execute(
                "SELECT artifact_id FROM artifact_comments WHERE comment_id = ?",
                (line.comment_id,),
            ).fetchone()
            if found is None:
                return _unknown(line.comment_id)
            marked = _mark(c, found[0], by, asker, outside, at)
            if marked is not None:
                # An artifact this asker can't know of has no comment either.
                hidden = marked.kind == "invalid_input"
                return _unknown(line.comment_id) if hidden else marked
            return add_comment_line(c, found[0], line, by, None, at)

        return self._write(body)

    def _write(self, body: Body[None]) -> None | Failure:
        # What the caller gave was checked before, so a value that does not
        # fit here was read from a row that is damaged.
        try:
            return write(self._connection, _SOURCE, body)
        except ValueError:
            return damaged("A comment's row does not fit its record.", _SOURCE)

    async def on(self, artifact_id: str) -> tuple[ArtifactComment, ...] | Failure:
        """Give every comment on the artifact, oldest first."""
        return self._read("m.artifact_id = ?", (artifact_id,), _FIRST_LINE)

    async def get(self, comment_id: str) -> ArtifactComment | None | Failure:
        """Give one comment, or None when there is none."""
        found = self._read("m.comment_id = ?", (comment_id,), _FIRST_LINE)
        if isinstance(found, Failure):
            return found
        return found[0] if found else None

    async def waiting(self) -> tuple[ArtifactComment, ...] | Failure:
        """Give every comment whose newest line is `waiting`, on any artifact."""
        where = f"{_NEWEST_LINE}.state = 'waiting' AND {_KEPT}"
        return self._read(where, (), _NEWEST_LINE)

    async def mark(self) -> str | Failure:
        """Give the mark of all comments together, as they are now."""
        return read(self._connection, _SOURCE, _mark_of_all)

    async def in_chat(self, session_id: str) -> tuple[ArtifactComment, ...] | Failure:
        """Give every comment shown in this chat, oldest first."""
        where = f"m.session_id = ? AND {_KEPT}"
        return self._read(where, (session_id,), _FIRST_LINE)

    def _read(
        self, where: str, values: tuple[str, ...], ordered_by: str
    ) -> tuple[ArtifactComment, ...] | Failure:
        # `where` and `ordered_by` are written in this file, and never typed.
        def body(c: sqlite3.Connection) -> tuple[ArtifactComment, ...]:
            rows = c.execute(
                f"{_SELECT} WHERE {where} ORDER BY {ordered_by}.at, m.comment_id",
                values,
            ).fetchall()
            return tuple(_comment_of(row, _lines_of(c, row[0])) for row in rows)

        try:
            return read(self._connection, _SOURCE, body)
        except ValueError:
            return damaged("A comment's row does not fit its record.", _SOURCE)


def _mark_of_all(c: sqlite3.Connection) -> str:
    # Lines are only ever added, but for those of a comment that was deleted,
    # brought back or emptied. The newest delete tells two of those apart that
    # leave as many lines.
    count, newest = c.execute(
        "SELECT count(*), coalesce(max(at), '') FROM artifact_comment_lines"
    ).fetchone()
    (deleted,) = c.execute(
        "SELECT coalesce(max(deleted_at), '') FROM deleted_things"
        " WHERE kind = 'comment' AND emptied_at IS NULL"
    ).fetchone()
    return f"{count} {newest} {deleted}"


def add_comment_line(
    c: sqlite3.Connection,
    artifact_id: str,
    line: NewCommentLine,
    by: ChangedBy,
    landed_in: int | None,
    at: str,
) -> None | Failure:
    """Add a line to a comment on the artifact, inside the caller's transaction."""
    newest = c.execute(
        "SELECT max(l.number) FROM artifact_comment_lines AS l"
        " JOIN artifact_comments AS m USING (comment_id)"
        " WHERE m.comment_id = ? AND m.artifact_id = ?",
        (line.comment_id, artifact_id),
    ).fetchone()[0]
    if newest is None:
        return _unknown(line.comment_id)
    number = line.after + 1
    values = (saved_json(by_json(by)), line.state, line.text, landed_in)
    saved = c.execute(
        "SELECT made_by, state, text, landed_in FROM artifact_comment_lines"
        " WHERE comment_id = ? AND number = ?",
        (line.comment_id, number),
    ).fetchone()
    if saved == values:
        return None
    if newest != line.after:
        return _conflict("comment_moved", "The comment has a newer line.")
    c.execute(
        "INSERT INTO artifact_comment_lines"
        " (comment_id, number, at, made_by, state, text, landed_in)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (line.comment_id, number, at, *values),
    )
    return None


def _add(c: sqlite3.Connection, comment: NewComment, at: str) -> None | Failure:
    artifact_id = comment.artifact_id
    kept = kept_artifact(c, artifact_id, comment.asker, _SOURCE)
    if isinstance(kept, Failure):
        return kept
    marked = None if comment.marked is None else saved_json(comment.marked)
    values = (
        comment.comment_id,
        artifact_id,
        comment.part_id,
        comment.at_version,
        marked,
        comment.session_id,
        int(comment.written_in_chat),
    )
    saved = c.execute(
        f"SELECT {_COMMENT} FROM artifact_comments WHERE comment_id = ?",
        (comment.comment_id,),
    ).fetchone()
    if saved is not None:
        lines = _lines_of(c, comment.comment_id)
        if not lines:
            raise ValueError("a comment has no first line")
        said = (lines[0].text, lines[0].by)
        if saved == values and said == (comment.text, comment.by):
            return _mark(c, artifact_id, comment.by, comment.asker, comment.outside, at)
        return _conflict("same_comment", "Another comment is saved under this id.")
    if is_deleted(c, ThingName("comment", comment.comment_id)):
        return _conflict("same_comment", "The comment with this id was deleted.")
    if not 1 <= comment.at_version <= kept.version:
        return _invalid(f"The artifact has no version {comment.at_version}.")
    if comment.part_id is not None:
        rows = PartRows(c, artifact_id, kept.version)
        if rows.layout_at(comment.part_id, comment.at_version) is None:
            return _invalid(f"The artifact had no part {comment.part_id} then.")
    c.execute(
        f"INSERT INTO artifact_comments ({_COMMENT}) VALUES (?, ?, ?, ?, ?, ?, ?)",
        values,
    )
    c.execute(
        f"INSERT INTO artifact_comment_lines (comment_id, {_LINE})"
        " VALUES (?, 1, ?, ?, 'waiting', ?, NULL)",
        (comment.comment_id, at, saved_json(by_json(comment.by)), comment.text),
    )
    return _mark(c, artifact_id, comment.by, comment.asker, comment.outside, at)


def _mark(
    c: sqlite3.Connection,
    artifact_id: str,
    by: ChangedBy,
    asker: Asker,
    outside: bool,
    at: str,
) -> Failure | None:
    # A comment's words are read with the artifact, so they mark it as a
    # change of it would.
    kept = kept_artifact(c, artifact_id, asker, _SOURCE)
    if isinstance(kept, Failure):
        return kept
    gained = leave_marks(c, kept, asker, outside)
    after: JsonObject = {}
    if gained.kept_here:
        after = {"kept_here": True}
    if gained.outside:
        after = {**after, "outside": True}
    if after:
        before: JsonObject = dict.fromkeys(after, False)
        thing = ThingName("artifact", artifact_id, at=kept.version)
        insert_changes(c, (ThingChange(thing, "changed", at, by, before, after),))
    return None


def _lines_of(c: sqlite3.Connection, comment_id: str) -> tuple[CommentLine, ...]:
    rows = c.execute(
        f"SELECT {_LINE} FROM artifact_comment_lines WHERE comment_id = ?"
        " ORDER BY number",
        (comment_id,),
    )
    return tuple(
        CommentLine(
            number=number,
            at=at,
            by=by_from_json(read_saved_json(by)),
            state=state,
            text=text,
            landed_in=landed_in,
        )
        for number, at, by, state, text, landed_in in rows
    )


def _comment_of(
    row: tuple[object, ...], lines: tuple[CommentLine, ...]
) -> ArtifactComment:
    comment_id, artifact_id, part_id, at_version, marked, session_id, in_chat = row
    return ArtifactComment(
        comment_id=str(comment_id),
        artifact_id=str(artifact_id),
        part_id=cast(str | None, part_id),
        at_version=int(str(at_version)),
        marked=None
        if marked is None
        else from_stored(MarkedWords, read_saved_json(str(marked))),
        session_id=cast(str | None, session_id),
        written_in_chat=in_chat == 1,
        lines=lines,
    )


def _unknown(comment_id: str) -> Failure:
    return _invalid(f"There is no comment {comment_id}.")


def _invalid(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)


def _conflict(check: str, message: str) -> Failure:
    return Failure(
        kind="conflict",
        effect="none",
        message=message,
        source=_SOURCE,
        detail={"check": check},
    )
