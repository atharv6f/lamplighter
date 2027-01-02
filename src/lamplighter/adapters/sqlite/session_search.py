"""Finds words in the saved sessions, by scans of the events table."""

import sqlite3
from collections.abc import Sequence
from typing import Any

from lamplighter.adapters.sqlite.casefold import add_casefold, holds_every
from lamplighter.adapters.sqlite.kept_sessions import (
    YOUR_ACTS,
    ever_kept,
    kept_now,
)
from lamplighter.adapters.sqlite.transaction import read
from lamplighter.core.event_types import (
    REPLY_READY,
    SESSION_NAMED,
    SESSION_STARTED,
    TOOL_RESULT,
)
from lamplighter.core.job_runs import brief_alone
from lamplighter.core.reply_footer import above_footer
from lamplighter.ports import (
    COMMENT_CHANNEL,
    HANDED_CHANNEL,
    RUN_STARTED,
    USER_MESSAGE,
    Failure,
    FoundInRun,
    FoundName,
    FoundSource,
    FoundText,
)

_SOURCE = "SessionSearch/sqlite"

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
    OR json_extract({event}.payload, '$.before.outside') = 1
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

# Whether a message is a ready answer you pressed, whose words are the model's.
_PRESSED = "json_type(e.payload, '$.answers') IS 'text'"

# Whether a found text may hold such text: its own event does, or it is the
# model's words, in a session that had read some before.
_MAY_HOLD_OUTSIDE = """(
  {own} OR (e.type = '{reply}' OR {pressed}) AND EXISTS (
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

# The first event of a session, which names the chat a helper works for, or
# the job of a run.
_START = """SELECT 1 FROM events AS s
    WHERE s.session_id = {session} AND s.seq = 1 AND s.type = '{started}'"""

# Not a check's look, which is shown nowhere. Not a helper's session, nor a run of
# a job that is gone: both outlive what you deleted, and hold its words. A comment's
# helper has a session you never see: its words are read under the comment. Nor do
# you see a handed call's: what it sent is in the artifact it came from.
_NOT_LEFT_OVER = f"""AND NOT EXISTS (
  {_START} AND (
    json_type(s.payload, '$.parent') = 'object'
    OR json_extract(s.payload, '$.channel') IN {{helpers}}
    OR json_type(s.payload, '$.look') = 'true'
    OR json_type(s.payload, '$.job') = 'text' AND NOT EXISTS (
      SELECT 1 FROM jobs AS j WHERE j.job_id = json_extract(s.payload, '$.job')
    )
  )
)"""

# The channels whose sessions you never see.
_HELPERS = f"('{COMMENT_CHANNEL}', '{HANDED_CHANNEL}')"

# The session of a chat of yours: no helper's of any kind and no run's.
_A_CHAT = f"""AND NOT EXISTS (
  {_START} AND (
    json_type(s.payload, '$.parent') = 'object'
    OR json_extract(s.payload, '$.channel') IN {{helpers}}
    OR json_type(s.payload, '$.job') = 'text'
  )
)"""

# Each side log's newest `session_named` that has a `name` key, the side
# log's own rows naming their session in the payload.
_NAMES = (
    YOUR_ACTS
    + """
SELECT json_extract(e.payload, '$.session'), json_extract(e.payload, '$.name'), e.at,
  {kept_here}
FROM events AS e
WHERE e.type = '{named}' AND json_type(e.payload, '$.name') = 'text'
  AND e.seq = (
    SELECT max(x.seq) FROM events AS x
    WHERE x.session_id = e.session_id AND x.type = '{named}'
      AND json_type(x.payload, '$.name') IS NOT NULL
  )
  {holds} {kept}
ORDER BY e.pos DESC
LIMIT ?
"""
)

# A text as it was saved, which is what a model reads in a past chat.
_SAVED = "json_extract(e.payload, '$.text')"

# A text as its chat shows it to you, and the function in SQL that gives it.
_SHOWN_TEXT = "lamplighter_shown_text"
_SHOWN = f"""{_SHOWN_TEXT}({_SAVED}, json_extract(e.payload, '$.footer'),
  json_extract(e.payload, '$.job_id'))"""

# Not a message that is the harness's line for its model: no chat shows it.
# `user_message` in core/link/project_message.py leaves out the same ones.
_IN_VIEW = """AND json_extract(e.payload, '$.follow_up') IS NULL
  AND json_extract(e.payload, '$.found') IS NULL"""

_FOUND = """
SELECT e.session_id, e.event_id, e.at, {text}, e.type,
  json_extract(e.payload, '$.outside'), json_extract(e.payload, '$.kind'),
  {pressed}, {kept_here},
  {once}, {may_hold_outside}, {replaced}
"""
_IS_TEXT = """e.type IN ('{message}', '{reply}')
  AND json_type(e.payload, '$.text') = 'text' {holds}"""

_TEXTS = f"""{YOUR_ACTS} {_FOUND} FROM events AS e
WHERE {_IS_TEXT} {_NOT_LEFT_OVER} {{only}}
ORDER BY e.pos DESC LIMIT ?
"""
# Read row by row, so a common word is found without going through the whole log.
_CHATS = f"""{YOUR_ACTS} {_FOUND} FROM events AS e
WHERE {_IS_TEXT} {_IN_VIEW} {_A_CHAT}
ORDER BY e.pos DESC
"""
# Only the sessions of one job's runs are read.
_RUNS = f"""{YOUR_ACTS} {_FOUND}
FROM occurrences AS o CROSS JOIN events AS e ON e.session_id = o.session_id
WHERE o.job_id = ? AND {_IS_TEXT} {_IN_VIEW}
ORDER BY e.pos DESC LIMIT 1
"""
_JOBS = """SELECT job_id FROM jobs WHERE json_extract(setup, '$.watch') IS NULL
ORDER BY made_at DESC, job_id"""


class SqliteSessionSearch:
    """Reads the events table to find words. Satisfies SessionSearch."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read through `connection`, which gains the functions it needs."""
        add_casefold(connection)
        connection.create_function(_SHOWN_TEXT, 3, _shown_text, deterministic=True)
        self._connection = connection

    async def names(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundName, ...] | Failure:
        """Give the sessions whose name holds every word, newest name first."""
        sql = _NAMES.format(
            kept_here=kept_now("json_extract(e.payload, '$.session')"),
            named=SESSION_NAMED,
            holds=holds_every("json_extract(e.payload, '$.name')", len(words)),
            kept=_NOT_LEFT_OVER.format(
                session="json_extract(e.payload, '$.session')",
                started=SESSION_STARTED,
                helpers=_HELPERS,
            ),
        )
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(sql, (*words, limit)).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        return tuple(
            FoundName(session_id=session, name=name, at=at, kept_here=bool(kept_here))
            for session, name, at, kept_here in rows
        )

    async def texts(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        """Give the messages and replies that hold every word, newest first."""
        sql = _filled(_TEXTS.replace("{only}", ""), _SAVED, words)
        return self._found(sql, words, limit)

    async def open_texts(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        """Give as `texts` does, with those that are `once_kept` left out first."""
        kept = f"{kept_now('e.session_id')} OR {ever_kept('e.session_id')}"
        sql = _TEXTS.replace("{only}", f"AND NOT ({kept})")
        return self._found(_filled(sql, _SAVED, words), words, limit)

    def _found(
        self, sql: str, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        return read(
            self._connection,
            _SOURCE,
            lambda c: tuple(map(_found_text, c.execute(sql, (*words, limit)))),
        )

    async def chats(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        """Give the newest text that holds every word in each chat, newest first."""
        sql = _filled(_CHATS, _SHOWN, words)

        def body(c: sqlite3.Connection) -> tuple[FoundText, ...]:
            found: dict[str, FoundText] = {}
            for row in c.execute(sql, tuple(words)):
                each = _found_text(row)
                found.setdefault(each.session_id, each)
                if len(found) >= limit:
                    break
            return tuple(found.values())

        return read(self._connection, _SOURCE, body)

    async def runs(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundInRun, ...] | Failure:
        """Give the newest text that holds every word in each job's runs."""
        sql = _filled(_RUNS, _SHOWN, words)

        def body(c: sqlite3.Connection) -> tuple[FoundInRun, ...]:
            found = [
                FoundInRun(job_id, _found_text(row))
                for (job_id,) in c.execute(_JOBS).fetchall()
                for row in c.execute(sql, (job_id, *words))
            ]
            found.sort(key=lambda each: each.text.at, reverse=True)
            return tuple(found[:limit])

        return read(self._connection, _SOURCE, body)


def _filled(sql: str, text: str, words: Sequence[str]) -> str:
    # `text` is the SQL of what is both looked in and given.
    return sql.format(
        text=text,
        kept_here=kept_now("e.session_id"),
        once=ever_kept("e.session_id"),
        may_hold_outside=_MAY_HOLD_OUTSIDE.format(
            own=_outside("e"),
            reply=REPLY_READY,
            pressed=_PRESSED,
            before=_outside("b"),
        ),
        pressed=_PRESSED,
        replaced=_REPLACED.format(message=USER_MESSAGE),
        message=USER_MESSAGE,
        reply=REPLY_READY,
        holds=holds_every(text, len(words)),
        session="e.session_id",
        started=SESSION_STARTED,
        helpers=_HELPERS,
    )


def _found_text(row: Sequence[Any]) -> FoundText:
    session, event_id, at, text, kind, outside, reply_kind, *marks = row
    pressed, kept_here, once, may_hold_outside, replaced = map(bool, marks)
    return FoundText(
        session_id=session,
        event_id=event_id,
        at=at,
        text=text,
        source=_source_of(kind, outside, reply_kind, pressed),
        kept_here=kept_here,
        once_kept=kept_here or once,
        may_hold_outside=may_hold_outside,
        replaced=replaced,
    )


def _shown_text(text: object, footer: str | None, job_id: str | None) -> str | None:
    # The chat's page leaves out a reply's footer, and the line for the model
    # over a job's brief.
    if not isinstance(text, str):
        return None
    return above_footer(text if job_id is None else brief_alone(text), footer)


def _outside(event: str) -> str:
    return _OUTSIDE.format(
        event=event, result=TOOL_RESULT, message=USER_MESSAGE, run=RUN_STARTED
    )


def _source_of(
    kind: str, outside: object, reply_kind: object, pressed: bool
) -> FoundSource:
    # A message is yours unless it passed on outside text or is an answer you
    # pressed; a reply is the model's, and any other kind of reply line is the
    # harness's own.
    if pressed:
        return "model"
    if kind == USER_MESSAGE:
        return "outside" if outside == 1 else "you"
    return "model" if reply_kind == "reply" else "harness"
