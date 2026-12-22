"""Reads a whole store folder, read-only, into the checker's record of what was saved.

It opens its own connection with `mode=ro`, so it can never write, and
reads through the stores' own adapters where a port gives every row. The
inbox and the outbox ports give only the rows still to do, so their
tables are read whole here.
"""

import dataclasses
import json
import sqlite3
from collections.abc import Coroutine, Mapping
from pathlib import Path
from typing import Any

from lamplighter.adapters.sqlite import (
    SqliteEffectLedger,
    SqliteEventLog,
    SqliteJobLedger,
)
from lamplighter.core import UPCASTERS
from lamplighter.ports import (
    Effect,
    Event,
    Failure,
    Inbound,
    OccurrenceRow,
    Outbound,
    from_stored,
    read_saved_json,
    service_session_id,
    upcast,
)
from tests.fake_clock import FakeClock
from tests.invariants import InboxRow, OutboxRow, Saved

# Far more than any test's store holds, so nothing is left out.
MOST_RECORD_BYTES = 1 << 30
MOST_ROWS = 1_000_000
EARLIEST = "2000-01-01T00:00:00Z"


def read_saved(folder: Path) -> Saved:
    """Give everything the store in `folder` holds.

    It may be called from inside a running event loop, such as a running
    service's, since it never waits.
    """
    path = (folder / "state.db").resolve()
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True, isolation_level=None)
    try:
        return _at_once(_read(connection))
    finally:
        connection.close()


def read_unsettled(folder: Path) -> Saved:
    """Give only the store's unsettled job rows and their sessions' events.

    It is enough to tell which jobs have a run open, and on a long run it
    reads far less than `read_saved`.
    """
    path = (folder / "state.db").resolve()
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True, isolation_level=None)
    try:
        return _at_once(_read_unsettled(connection))
    finally:
        connection.close()


def read_notices(folder: Path) -> tuple[Event, ...]:
    """Give the service's own session's events: its notices, oldest first.

    It reads one session, so a simulation can look at it every minute.
    """
    path = (folder / "state.db").resolve()
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True, isolation_level=None)
    try:
        log = SqliteEventLog(connection, UPCASTERS, MOST_RECORD_BYTES)
        return tuple(_found(_at_once(log.read(service_session_id(), 0))))
    finally:
        connection.close()


def read_questions(folder: Path) -> tuple[Event, ...]:
    """Give every question asked, of every chat and job, oldest first.

    It reads no other event, so a simulation can look at it every minute.
    """
    path = (folder / "state.db").resolve()
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            "SELECT * FROM events WHERE type = 'approval_asked' ORDER BY pos"
        ).fetchall()
    finally:
        connection.close()
    return tuple(
        _exported_event({**dict(row), "payload": json.loads(row["payload"])})
        for row in rows
    )


def read_occurrence(folder: Path, session_id: str) -> OccurrenceRow | None:
    """Give the job row whose run is that session, or None for any other session."""
    path = (folder / "state.db").resolve()
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True, isolation_level=None)
    try:
        return _found(_at_once(SqliteJobLedger(connection).of_session(session_id)))
    finally:
        connection.close()


async def _read_unsettled(connection: sqlite3.Connection) -> Saved:
    log = SqliteEventLog(connection, UPCASTERS, MOST_RECORD_BYTES)
    rows = _found(await SqliteJobLedger(connection).unsettled())
    events = {
        row.session_id: _found(await log.read(row.session_id, 0))
        for row in rows
        if row.session_id is not None
    }
    return Saved(events=events, occurrences=rows)


async def _read(connection: sqlite3.Connection) -> Saved:
    log = SqliteEventLog(connection, UPCASTERS, MOST_RECORD_BYTES)
    ledger = SqliteEffectLedger(connection, FakeClock(), MOST_RECORD_BYTES)
    sessions = _found(await log.sessions(None))
    events: dict[str, tuple[Event, ...]] = {}
    effects: list[Effect] = []
    for info in sessions:
        events[info.session_id] = _found(await log.read(info.session_id, 0))
    # A deleted session has no log, but a delete that left its effects
    # behind must still be seen.
    for session_id in sorted({*events, *_deleted(events)}):
        effects += _found(await ledger.effects_of(session_id))
    occurrences = _found(await SqliteJobLedger(connection).rows(EARLIEST, MOST_ROWS))
    return Saved(
        events=events,
        inbox=_inbox(connection),
        outbox=_outbox(connection),
        effects=tuple(effects),
        occurrences=occurrences,
    )


def _deleted(events: dict[str, tuple[Event, ...]]) -> set[str]:
    return {
        str(event.payload["session"])
        for event in events.get(service_session_id(), ())
        if event.type == "session_deleted"
    }


def _at_once[T](work: Coroutine[Any, Any, T]) -> T:
    # The SQLite adapters never wait, so a read ends in its first step, with
    # no event loop.
    try:
        work.send(None)
    except StopIteration as ended:
        return ended.value
    work.close()
    raise AssertionError("A read of the store waited.")


def _found[T](value: T | Failure) -> T:
    assert not isinstance(value, Failure), value
    return value


def _inbox(connection: sqlite3.Connection) -> tuple[InboxRow, ...]:
    rows = connection.execute(
        "SELECT inbound, routed_session_id, routed_seq FROM inbox ORDER BY inbox_id"
    ).fetchall()
    return tuple(
        InboxRow(
            from_stored(Inbound, read_saved_json(text)),
            None if session_id is None else (session_id, seq),
        )
        for text, session_id, seq in rows
    )


def _outbox(connection: sqlite3.Connection) -> tuple[OutboxRow, ...]:
    rows = connection.execute(
        "SELECT outbound, state FROM outbox ORDER BY outbox_id"
    ).fetchall()
    return tuple(
        OutboxRow(from_stored(Outbound, read_saved_json(text)), state)
        for text, state in rows
    )


def read_exported(folder: Path) -> Saved:
    """Give the rows a delete exported into `folder`: events, inbox and outbox.

    A deleted session's history lives on only there, so a checker reads it
    back to hold that session to the same rules as a kept one. The export
    holds the session's effects too, which this leaves out: no scenario
    that deletes a chat makes one.
    """
    events = [
        _exported_event(row)
        for name in ("events.jsonl", "side_log.jsonl")
        for row in _rows(folder / name)
    ]
    by_session: dict[str, list[Event]] = {}
    for event in sorted(events, key=lambda e: (e.session_id, e.seq)):
        by_session.setdefault(event.session_id, []).append(event)
    return Saved(
        events={session: tuple(found) for session, found in by_session.items()},
        inbox=tuple(
            InboxRow(
                from_stored(Inbound, row["inbound"]),
                None
                if row["routed_session_id"] is None
                else (row["routed_session_id"], row["routed_seq"]),
            )
            for row in _rows(folder / "inbox.jsonl")
        ),
        outbox=tuple(
            OutboxRow(from_stored(Outbound, row["outbound"]), row["state"])
            for row in _rows(folder / "outbox.jsonl")
        ),
    )


def with_exported(saved: Saved, exported: Saved) -> Saved:
    """Give the store's rows with an export's rows added, as if never deleted."""
    return dataclasses.replace(
        saved,
        events={**saved.events, **exported.events},
        inbox=(*saved.inbox, *exported.inbox),
        outbox=(*saved.outbox, *exported.outbox),
    )


def _rows(path: Path) -> list[Mapping[str, Any]]:
    lines = path.read_text("utf-8").splitlines()
    return [json.loads(line) for line in lines if line]


def _exported_event(row: Mapping[str, Any]) -> Event:
    v, payload = upcast(row["type"], row["v"], row["payload"], row["at"], UPCASTERS)
    return Event(
        session_id=row["session_id"],
        seq=row["seq"],
        pos=row["pos"],
        event_id=row["event_id"],
        type=row["type"],
        v=v,
        payload=payload,
        at=row["at"],
        run_id=row["run_id"],
        step=row["step"],
        duration_ms=row["duration_ms"],
        cause=row["cause"],
    )
