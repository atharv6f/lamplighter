"""Reads a whole store folder, read-only, into the checker's record of what was saved.

It opens its own connection with `mode=ro`, so it can never write, and
reads through the stores' own adapters where a port gives every row. The
inbox and the outbox ports give only the rows still to do, so their
tables are read whole here.
"""

import sqlite3
from collections.abc import Coroutine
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
    Outbound,
    from_stored,
    read_saved_json,
    service_session_id,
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
