"""Builds each kind of store the contract tests run against.

Every kind is built on a fresh folder with the same small size limits, so a
test of a limit stays quick.
"""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters import FileBlobStore
from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryConversations,
    InMemoryEffectLedger,
    InMemoryEventLog,
    InMemoryInbox,
    InMemoryJobLedger,
    InMemoryOutbox,
)
from lamplighter.adapters.sqlite import (
    SqliteConversations,
    SqliteEffectLedger,
    SqliteEventLog,
    SqliteInbox,
    SqliteJobLedger,
    SqliteOutbox,
    open_database,
)
from lamplighter.ports import (
    BlobStore,
    Conversations,
    EffectLedger,
    EventLog,
    Failure,
    Inbox,
    JobLedger,
    Outbox,
    Upcasters,
)
from tests.fake_clock import FakeClock

MAX_RECORD_BYTES = 2_000
MAX_BLOB_BYTES = 5_000


class InMemoryStores:
    """Stores that live in memory."""

    def __init__(self, folder: Path, clock: FakeClock) -> None:
        del folder
        self.clock = clock

    def log(self, upcasters: Upcasters) -> EventLog:
        return InMemoryEventLog(upcasters, MAX_RECORD_BYTES)

    def ledger(self) -> EffectLedger:
        return InMemoryEffectLedger(self.clock, MAX_RECORD_BYTES)

    def blobs(self) -> BlobStore:
        return InMemoryBlobStore(MAX_BLOB_BYTES)

    def inbox(self) -> Inbox:
        return InMemoryInbox(MAX_RECORD_BYTES)

    def outbox(self) -> Outbox:
        return InMemoryOutbox(self.clock, MAX_RECORD_BYTES)

    def job_ledger(self) -> JobLedger:
        return InMemoryJobLedger()

    def conversations(self) -> Conversations:
        return InMemoryConversations()

    def close(self) -> None:
        pass


class SqliteStores:
    """Stores on one SQLite file in the test's folder, sharing one connection."""

    def __init__(self, folder: Path, clock: FakeClock) -> None:
        self.clock = clock
        self.folder = folder
        connection = open_database(folder / "state.db", timeout_s=0.2)
        assert not isinstance(connection, Failure), connection
        self.connection: sqlite3.Connection = connection

    def log(self, upcasters: Upcasters) -> EventLog:
        return SqliteEventLog(self.connection, upcasters, MAX_RECORD_BYTES)

    def ledger(self) -> EffectLedger:
        return SqliteEffectLedger(self.connection, self.clock, MAX_RECORD_BYTES)

    def blobs(self) -> BlobStore:
        return FileBlobStore(self.folder / "blobs", self.clock, MAX_BLOB_BYTES)

    def inbox(self) -> Inbox:
        return SqliteInbox(self.connection, MAX_RECORD_BYTES)

    def outbox(self) -> Outbox:
        return SqliteOutbox(self.connection, self.clock, MAX_RECORD_BYTES)

    def job_ledger(self) -> JobLedger:
        return SqliteJobLedger(self.connection)

    def conversations(self) -> Conversations:
        return SqliteConversations(self.connection)

    def close(self) -> None:
        self.connection.close()


type Stores = InMemoryStores | SqliteStores


@dataclass(frozen=True)
class StoreKind:
    """One kind of store, and how to build it on a folder."""

    make: Callable[[Path, FakeClock], Stores]


KINDS = {
    "in_memory": StoreKind(make=InMemoryStores),
    "sqlite": StoreKind(make=SqliteStores),
}
