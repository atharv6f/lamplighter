"""Finds words in the saved sessions, by one scan of the events table."""

import sqlite3
from collections.abc import Sequence

from lamplighter.adapters.sqlite.transaction import read
from lamplighter.core.event_types import REPLY_READY, SESSION_NAMED
from lamplighter.ports import (
    RUN_STARTED,
    USER_MESSAGE,
    Failure,
    FoundName,
    FoundSource,
    FoundText,
)

_SOURCE = "SessionSearch/sqlite"

# SQLite's own lower() folds only ASCII, so the text is folded by Python's
# casefold, which folds every script the same way the words were.
_FOLDED = "lamplighter_casefold"

# Whether any run of the session was private. A run's privacy makes its
# session private for good, as the fold says.
_PRIVATE = """EXISTS (
  SELECT 1 FROM events AS r
  WHERE r.session_id = {session} AND r.type = '{run}'
    AND json_extract(r.payload, '$.private') = 1
)"""

# Each side log's newest `session_named` that has a `name` key, the side
# log's own rows naming their session in the payload.
_NAMES = """
SELECT json_extract(e.payload, '$.session'), json_extract(e.payload, '$.name'), e.at,
  {private}
FROM events AS e
WHERE e.type = '{named}' AND json_type(e.payload, '$.name') = 'text'
  AND e.seq = (
    SELECT max(x.seq) FROM events AS x
    WHERE x.session_id = e.session_id AND x.type = '{named}'
      AND json_type(x.payload, '$.name') IS NOT NULL
  )
  {holds}
ORDER BY e.pos DESC
LIMIT ?
"""

_TEXTS = """
SELECT e.session_id, e.event_id, e.at, json_extract(e.payload, '$.text'), e.type,
  json_extract(e.payload, '$.outside'), json_extract(e.payload, '$.kind'), {private}
FROM events AS e
WHERE e.type IN ('{message}', '{reply}') AND json_type(e.payload, '$.text') = 'text'
  {holds}
ORDER BY e.pos DESC
LIMIT ?
"""


class SqliteSessionSearch:
    """Reads the events table to find words. Satisfies SessionSearch."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read through `connection`, which gains the fold it needs."""
        connection.create_function(_FOLDED, 1, _casefold, deterministic=True)
        self._connection = connection

    async def names(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundName, ...] | Failure:
        """Give the sessions whose name holds every word, newest name first."""
        sql = _NAMES.format(
            private=_PRIVATE.format(
                session="json_extract(e.payload, '$.session')", run=RUN_STARTED
            ),
            named=SESSION_NAMED,
            holds=_holds("json_extract(e.payload, '$.name')", words),
        )
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(sql, (*words, limit)).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        return tuple(
            FoundName(session_id=session, name=name, at=at, private=bool(private))
            for session, name, at, private in rows
        )

    async def texts(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        """Give the messages and replies that hold every word, newest first."""
        sql = _TEXTS.format(
            private=_PRIVATE.format(session="e.session_id", run=RUN_STARTED),
            message=USER_MESSAGE,
            reply=REPLY_READY,
            holds=_holds("json_extract(e.payload, '$.text')", words),
        )
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(sql, (*words, limit)).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        return tuple(
            FoundText(
                session_id=session,
                event_id=event_id,
                at=at,
                text=text,
                source=_source_of(kind, outside, reply_kind),
                private=bool(private),
            )
            for session, event_id, at, text, kind, outside, reply_kind, private in rows
        )


def _holds(column: str, words: Sequence[str]) -> str:
    # One condition for each word, each passed as a parameter.
    return "".join(f" AND instr({_FOLDED}({column}), ?) > 0" for _ in words)


def _casefold(text: object) -> str | None:
    return text.casefold() if isinstance(text, str) else None


def _source_of(kind: str, outside: object, reply_kind: object) -> FoundSource:
    # A message is yours unless it passed on outside text; a reply is the
    # model's, and any other kind of reply line is the harness's own.
    if kind == USER_MESSAGE:
        return "outside" if outside == 1 else "you"
    return "model" if reply_kind == "reply" else "harness"
