"""Finds words in the saved sessions, by one scan of the events table."""

import sqlite3
from collections.abc import Sequence

from lamplighter.adapters.sqlite.casefold import add_casefold, holds_every
from lamplighter.adapters.sqlite.transaction import read
from lamplighter.core.event_types import (
    PRIVACY_CHANGED,
    REPLY_READY,
    SESSION_NAMED,
)
from lamplighter.ports import (
    RUN_STARTED,
    USER_MESSAGE,
    Failure,
    FoundName,
    FoundSource,
    FoundText,
)

_SOURCE = "SessionSearch/sqlite"

# What you last set Private to for each chat you set it for. In a query with
# one `max`, SQLite takes the other columns from the row that has it.
_SET = """
WITH set_private AS MATERIALIZED (
  SELECT json_extract(payload, '$.session') AS session,
    json_extract(payload, '$.to') AS private, max(pos) AS pos
  FROM events WHERE type = '{changed}' GROUP BY session_id
)
"""

# Whether the session is private now, as the fold says: you last set it to
# private, or a run of it was private since, or ever if you never set it.
_PRIVATE = """(
  EXISTS (
    SELECT 1 FROM set_private AS p WHERE p.session = {session} AND p.private = 1
  ) OR EXISTS (
    SELECT 1 FROM events AS r
    WHERE r.session_id = {session} AND r.type = '{run}'
      AND json_extract(r.payload, '$.private') = 1
      AND r.pos > coalesce(
        (SELECT p.pos FROM set_private AS p WHERE p.session = {session}), 0
      )
  )
)"""

# Whether any run of the session was private.
_ONCE = """EXISTS (
  SELECT 1 FROM events AS r
  WHERE r.session_id = e.session_id AND r.type = '{run}'
    AND json_extract(r.payload, '$.private') = 1
)"""

# Each side log's newest `session_named` that has a `name` key, the side
# log's own rows naming their session in the payload.
_NAMES = (
    _SET
    + """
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
)

_TEXTS = (
    _SET
    + """
SELECT e.session_id, e.event_id, e.at, json_extract(e.payload, '$.text'), e.type,
  json_extract(e.payload, '$.outside'), json_extract(e.payload, '$.kind'), {private},
  {once}
FROM events AS e
WHERE e.type IN ('{message}', '{reply}') AND json_type(e.payload, '$.text') = 'text'
  {holds}
ORDER BY e.pos DESC
LIMIT ?
"""
)


class SqliteSessionSearch:
    """Reads the events table to find words. Satisfies SessionSearch."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read through `connection`, which gains the fold it needs."""
        add_casefold(connection)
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
            changed=PRIVACY_CHANGED,
            holds=holds_every("json_extract(e.payload, '$.name')", len(words)),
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
            once=_ONCE.format(run=RUN_STARTED),
            changed=PRIVACY_CHANGED,
            message=USER_MESSAGE,
            reply=REPLY_READY,
            holds=holds_every("json_extract(e.payload, '$.text')", len(words)),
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
                once_private=bool(private or once),
            )
            for (
                session,
                event_id,
                at,
                text,
                kind,
                outside,
                reply_kind,
                private,
                once,
            ) in rows
        )


def _source_of(kind: str, outside: object, reply_kind: object) -> FoundSource:
    # A message is yours unless it passed on outside text; a reply is the
    # model's, and any other kind of reply line is the harness's own.
    if kind == USER_MESSAGE:
        return "outside" if outside == 1 else "you"
    return "model" if reply_kind == "reply" else "harness"
