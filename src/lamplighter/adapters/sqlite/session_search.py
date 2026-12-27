"""Finds words in the saved sessions, by one scan of the events table."""

import sqlite3
from collections.abc import Sequence

from lamplighter.adapters.sqlite.casefold import add_casefold, holds_every
from lamplighter.adapters.sqlite.transaction import read
from lamplighter.core.event_types import (
    PRIVACY_CHANGED,
    REPLY_READY,
    SESSION_NAMED,
    TOOL_RESULT,
)
from lamplighter.ports import (
    COMMENT_CHANNEL,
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

# Whether an event holds text you did not type, as `holds_outside_text` in
# core/taint.py says it for an event that is read. Its contract tests hold
# the two together.
_OUTSIDE = """(
  {event}.type = '{result}' AND json_extract({event}.payload, '$.tainted') = 1
  OR {event}.type = '{message}' AND (
    json_extract({event}.payload, '$.outside') = 1
    OR json_extract({event}.payload, '$.about.outside') = 1
    OR json_extract({event}.payload, '$.commented.outside') = 1
    OR EXISTS (
      SELECT 1 FROM json_each({event}.payload, '$.answered_comments') AS a
      WHERE json_extract(a.value, '$.outside') = 1
    )
    OR json_type({event}.payload, '$.repair') <> 'null'
    OR json_array_length({event}.payload, '$.images') > 0
    OR json_array_length({event}.payload, '$.files') > 0
    OR EXISTS (
      SELECT 1 FROM json_each({event}.payload, '$.links') AS k
      WHERE json_extract(k.value, '$.outside') = 1
    )
  )
  OR {event}.type = '{run}' AND (
    json_array_length({event}.payload, '$.preloaded_sets') > 0
    OR json_extract({event}.payload, '$.workspace.tainted') = 1
  )
)"""

# Whether a found text may hold such text: its own event does, or it is a
# reply its session gave after an event that does.
_MAY_HOLD_OUTSIDE = """(
  {own} OR e.type = '{reply}' AND EXISTS (
    SELECT 1 FROM events AS b
    WHERE b.session_id = e.session_id AND b.seq < e.seq AND {before}
  )
)"""

# Whether you changed a message since, from this text's own on or before it.
# `live_path` in core/live_path.py takes the same texts out of a chat.
_REPLACED = """EXISTS (
  SELECT 1 FROM events AS n JOIN events AS o
    ON o.session_id = n.session_id
    AND o.event_id = json_extract(n.payload, '$.replaces')
  WHERE n.session_id = e.session_id AND n.type = '{message}'
    AND n.seq > e.seq AND o.seq <= e.seq
)"""

# Whether the session is the helper of a comment. Its words are read under the
# comment, and its session is one you never see.
_COMMENTS = """EXISTS (
  SELECT 1 FROM events AS f
  WHERE f.session_id = e.session_id AND f.seq = 1
    AND json_extract(f.payload, '$.channel') = '{comments}'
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
  {once}, {may_hold_outside}, {replaced}
FROM events AS e
WHERE e.type IN ('{message}', '{reply}') AND json_type(e.payload, '$.text') = 'text'
  AND NOT {comments}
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
            may_hold_outside=_MAY_HOLD_OUTSIDE.format(
                own=_outside("e"), reply=REPLY_READY, before=_outside("b")
            ),
            replaced=_REPLACED.format(message=USER_MESSAGE),
            comments=_COMMENTS.format(comments=COMMENT_CHANNEL),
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
                may_hold_outside=bool(may_hold_outside),
                replaced=bool(replaced),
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
                may_hold_outside,
                replaced,
            ) in rows
        )


def _outside(event: str) -> str:
    return _OUTSIDE.format(
        event=event, result=TOOL_RESULT, message=USER_MESSAGE, run=RUN_STARTED
    )


def _source_of(kind: str, outside: object, reply_kind: object) -> FoundSource:
    # A message is yours unless it passed on outside text; a reply is the
    # model's, and any other kind of reply line is the harness's own.
    if kind == USER_MESSAGE:
        return "outside" if outside == 1 else "you"
    return "model" if reply_kind == "reply" else "harness"
