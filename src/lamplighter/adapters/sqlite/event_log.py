"""The event log on the store's SQLite file."""

import dataclasses
import sqlite3
from collections.abc import Sequence
from typing import Any

from lamplighter.adapters.sqlite.deleted_things import is_deleted
from lamplighter.adapters.sqlite.errors import damaged
from lamplighter.adapters.sqlite.link_store import set_links
from lamplighter.adapters.sqlite.transaction import read, write
from lamplighter.core.links_in_events import links_in
from lamplighter.ports import (
    RUN_STARTED,
    UNDO_PLANNED,
    Event,
    Failure,
    NewEvent,
    SessionInfo,
    SessionState,
    ThingName,
    Upcasters,
    check_append,
    check_read,
    check_tail,
    event_id_for,
    json_in_order,
    read_saved_json,
    upcast,
)

_SOURCE = "EventLog/sqlite"

_COLUMNS = (
    "session_id, seq, pos, event_id, type, v, payload, at,"
    " run_id, step, duration_ms, cause"
)

_INSERT = (
    "INSERT INTO events (session_id, seq, event_id, type, v, payload, at,"
    " run_id, step, duration_ms, cause) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)

# The last event of each session, and the last run mark of each session.
# The last of these in a session says whether it has work a kill cut off.
_OPEN_MARKS = (RUN_STARTED, UNDO_PLANNED)
# It goes from one session id to the next by the index, and reads each session from its
# end back to its last mark. That is a step or two for a run that ended, the whole run
# for one still open, and every event of a session that never has a run, such as the
# service's own notices. Reading every event of every session, on a store of thousands,
# took most of the time of each change the app was told of.
_SESSIONS = """
WITH RECURSIVE ids (id) AS (
  SELECT MIN(session_id) FROM events
  UNION ALL
  SELECT (SELECT MIN(session_id) FROM events WHERE session_id > ids.id)
    FROM ids WHERE ids.id IS NOT NULL
)
SELECT ids.id, last.seq, last.at,
       (SELECT mark.type FROM events AS mark
         WHERE mark.session_id = ids.id
           AND mark.type IN ('run_started', 'run_end', 'undo_planned',
                             'effects_undone')
         ORDER BY mark.seq DESC LIMIT 1)
  FROM ids
  JOIN events AS last
    ON last.session_id = ids.id
   AND last.seq = (SELECT MAX(seq) FROM events WHERE session_id = ids.id)
 ORDER BY ids.id
"""

# The index `events_run` holds exactly these rows, so this reads one row.
_SESSION_OF_RUN = (
    "SELECT session_id FROM events WHERE type = 'run_started' AND run_id = ?"
)


class SqliteEventLog:
    """Keeps events in the store's events table. Satisfies EventLog.

    It shares the connection that `open_database` gave, and runs each call as
    one transaction on the caller's thread, so calls never interleave.
    """

    def __init__(
        self,
        connection: sqlite3.Connection,
        upcasters: Upcasters,
        max_record_bytes: int,
    ) -> None:
        self._connection = connection
        self._upcasters = upcasters
        self._max_record_bytes = max_record_bytes

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        """Save a batch at the end of a session, and give the new last place."""
        refused = check_append(
            session_id, events, expected_seq, self._max_record_bytes, _SOURCE
        )
        if refused is not None:
            return refused

        def body(connection: sqlite3.Connection) -> int | Failure:
            last = last_seq(connection, session_id)
            if last != expected_seq:
                return Failure(
                    kind="conflict",
                    effect="none",
                    message="The session's last seq is not expected_seq.",
                    source=_SOURCE,
                    detail={"last_seq": last},
                )
            if last == 0 and is_deleted(connection, ThingName("chat", session_id)):
                return Failure(
                    kind="conflict",
                    effect="none",
                    message="The session was deleted.",
                    source=_SOURCE,
                    detail={"check": "deleted"},
                )
            return insert_events(connection, session_id, expected_seq, events)

        return write(self._connection, _SOURCE, body)

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        """Give every event of a session after `after_seq`, in order."""
        refused = check_read(session_id, after_seq, _SOURCE)
        if refused is not None:
            return refused
        rows = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                f"SELECT {_COLUMNS} FROM events"
                " WHERE session_id = ? AND seq > ? ORDER BY seq",
                (session_id, after_seq),
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        events = self._events(rows)
        if isinstance(events, Failure):
            return events
        for expected, event in enumerate(events, start=after_seq + 1):
            if event.seq != expected:
                return damaged(
                    f"Session {session_id} has a gap in seq before {event.seq}.",
                    _SOURCE,
                )
        return events

    async def sessions(
        self, state: SessionState | None
    ) -> tuple[SessionInfo, ...] | Failure:
        """Give one summary per session in that state, or all, by session id."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(_SESSIONS).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        infos = (
            SessionInfo(
                session_id=session_id,
                last_seq=last_seq,
                last_at=last_at,
                state="unfinished" if mark in _OPEN_MARKS else "idle",
            )
            for session_id, last_seq, last_at, mark in rows
        )
        return tuple(info for info in infos if state is None or info.state == state)

    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        """Give up to `limit` events from all sessions after `after_pos`."""
        refused = check_tail(after_pos, limit, _SOURCE)
        if refused is not None:
            return refused
        rows = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                f"SELECT {_COLUMNS} FROM events WHERE pos > ? ORDER BY pos LIMIT ?",
                (after_pos, limit),
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        return self._events(rows)

    async def head(self) -> int | Failure:
        """Give the newest position given out so far, or 0."""
        return read(self._connection, _SOURCE, head_pos)

    async def session_of_run(self, run_id: str) -> str | None | Failure:
        """Give the session a run started in, or None for a run never saved."""
        row = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                _SESSION_OF_RUN, (run_id,)
            ).fetchone(),
        )
        if isinstance(row, Failure) or row is None:
            return row
        return row[0]

    def _events(self, rows: list[Any]) -> tuple[Event, ...] | Failure:
        events: list[Event] = []
        for row in rows:
            try:
                event = _event(row)
            except ValueError:
                return damaged(f"The event at pos {row[2]} does not fit.", _SOURCE)
            v, payload = upcast(
                event.type, event.v, event.payload, event.at, self._upcasters
            )
            events.append(dataclasses.replace(event, v=v, payload=payload))
        return tuple(events)


def head_pos(connection: sqlite3.Connection) -> int:
    """Give the newest position the log has given out, or 0 before any event.

    The table's counter keeps the highest position ever given out, so the
    answer never goes back when a delete removes the newest rows.
    """
    found = connection.execute(
        "SELECT seq FROM sqlite_sequence WHERE name = 'events'"
    ).fetchone()
    return 0 if found is None else found[0]


def last_seq(connection: sqlite3.Connection, session_id: str) -> int:
    """Give the seq of a session's newest event, or 0 for a session with none."""
    (last,) = connection.execute(
        "SELECT COALESCE(MAX(seq), 0) FROM events WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    return last


def insert_events(
    connection: sqlite3.Connection,
    session_id: str,
    after_seq: int,
    events: Sequence[NewEvent],
) -> int:
    """Write checked events after `after_seq`, and give the session's new last seq.

    It runs inside a transaction the caller holds, and the caller has read
    `after_seq` in it. Every writer of events in this package uses it, so
    each row is made one way, and no event is saved without its links.
    """
    rows = [
        _row(session_id, after_seq + 1 + place, event)
        for place, event in enumerate(events)
    ]
    connection.executemany(_INSERT, rows)
    for seq, event in enumerate(events, start=after_seq + 1):
        for links in links_in(session_id, seq, event):
            set_links(connection, links)
    return after_seq + len(rows)


def _row(session_id: str, seq: int, event: NewEvent) -> tuple[object, ...]:
    return (
        session_id,
        seq,
        event.event_id or event_id_for(session_id, seq),
        event.type,
        event.v,
        # In order: a model is sent its earlier calls as it wrote them.
        json_in_order(event.payload),
        event.at,
        event.run_id,
        event.step,
        event.duration_ms,
        event.cause,
    )


def _event(row: Any) -> Event:
    session_id, seq, pos, event_id, kind, v, payload, at, run_id, step, ms, cause = row
    plain = read_saved_json(payload)
    if not isinstance(plain, dict):
        raise ValueError("a payload is a JSON object")
    return Event(
        session_id=session_id,
        seq=seq,
        pos=pos,
        event_id=event_id,
        type=kind,
        v=v,
        payload=plain,
        at=at,
        run_id=run_id,
        step=step,
        duration_ms=ms,
        cause=cause,
    )
