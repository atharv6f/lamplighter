"""Reads a whole store folder, read-only, into the checker's record of what was saved.

It opens its own connection with `mode=ro`, so it can never write, and
reads through the stores' own adapters where a port gives every row. The
inbox and the outbox ports give only the rows still to do, so their
tables are read whole here.
"""

import asyncio
import sqlite3
from pathlib import Path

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
)
from tests.fake_clock import FakeClock
from tests.invariants import InboxRow, OutboxRow, Saved

# Far more than any test's store holds, so nothing is left out.
MOST_RECORD_BYTES = 1 << 30
MOST_ROWS = 1_000_000
EARLIEST = "2000-01-01T00:00:00Z"


def read_saved(folder: Path) -> Saved:
    """Give everything the store in `folder` holds."""
    path = (folder / "state.db").resolve()
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True, isolation_level=None)
    try:
        return asyncio.run(_read(connection))
    finally:
        connection.close()


async def _read(connection: sqlite3.Connection) -> Saved:
    log = SqliteEventLog(connection, UPCASTERS, MOST_RECORD_BYTES)
    ledger = SqliteEffectLedger(connection, FakeClock(), MOST_RECORD_BYTES)
    sessions = _found(await log.sessions(None))
    events: dict[str, tuple[Event, ...]] = {}
    effects: list[Effect] = []
    for info in sessions:
        events[info.session_id] = _found(await log.read(info.session_id, 0))
        effects += _found(await ledger.effects_of(info.session_id))
    occurrences = _found(await SqliteJobLedger(connection).rows(EARLIEST, MOST_ROWS))
    return Saved(
        events=events,
        inbox=_inbox(connection),
        outbox=_outbox(connection),
        effects=tuple(effects),
        occurrences=occurrences,
    )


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
