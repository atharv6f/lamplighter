"""Reads from a store what a measurement judges: events, job rows and outbox rows.

Each call opens the store for itself and closes it, so it can read while
the service runs on the store, as `lamplighter jobs list` does.
"""

import asyncio
import sqlite3
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

from lamplighter.adapters.sqlite import (
    SqliteEventLog,
    SqliteJobLedger,
    SqliteOutbox,
    open_database,
)
from lamplighter.adapters.system_clock import SystemClock
from lamplighter.core import UPCASTERS
from lamplighter.ports import Event, Failure, OccurrenceRow, OutboxRow

# The settings' store.max_record_bytes, which every record read must fit.
MOST_RECORD_BYTES = 4_194_304
# Rows due at or after this are every row a measurement's store holds.
_ALWAYS = "2000-01-01T00:00:00.000000Z"
_MOST_ROWS = 1_000


def _read[T](
    store: Path,
    reading: Callable[[sqlite3.Connection], Coroutine[Any, Any, T | Failure]],
) -> T:
    connection = open_database(store / "state.db", 5.0)
    if isinstance(connection, Failure):
        raise SystemExit(connection.message)
    try:
        found = asyncio.run(reading(connection))
    finally:
        connection.close()
    if isinstance(found, Failure):
        raise SystemExit(found.message)
    return found


def read_session(store: Path, session: str) -> tuple[Event, ...]:
    """Give the session's events, each brought to its newest version."""
    return _read(
        store,
        lambda connection: SqliteEventLog(
            connection, UPCASTERS, MOST_RECORD_BYTES
        ).read(session, 0),
    )


def session_ids(store: Path) -> tuple[str, ...]:
    """Give the id of every session in the store, a sub-run's child's too."""
    infos = _read(
        store,
        lambda connection: SqliteEventLog(
            connection, UPCASTERS, MOST_RECORD_BYTES
        ).sessions(None),
    )
    return tuple(info.session_id for info in infos)


def job_rows(store: Path, job_id: str) -> list[OccurrenceRow]:
    """Give the job's rows of the run ledger, oldest first."""
    rows = _read(
        store,
        lambda connection: SqliteJobLedger(connection).rows(_ALWAYS, _MOST_ROWS),
    )
    return [row for row in reversed(rows) if row.job_id == job_id]


def outbox_rows(store: Path, session: str) -> tuple[OutboxRow, ...]:
    """Give the session's rows of the outbox."""
    return _read(
        store,
        lambda connection: SqliteOutbox(
            connection, SystemClock(), MOST_RECORD_BYTES
        ).rows_of(session),
    )
