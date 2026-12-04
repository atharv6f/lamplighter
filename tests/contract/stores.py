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
    InMemoryMemoryStore,
    InMemoryOutbox,
)
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.adapters.redacting import (
    RedactingBlobStore,
    RedactingEffectLedger,
    RedactingEventLog,
    RedactingInbox,
    RedactingMemoryStore,
    Redaction,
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
    MemoryStore,
    Outbox,
    Secret,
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

    def memory(self) -> MemoryStore:
        return InMemoryMemoryStore()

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

    def memory(self) -> MemoryStore:
        # The memory store is files, not SQLite, but it lives in the same
        # store folder, so this kind is the one on a real disk.
        return FileMemoryStore(self.folder / "memory")

    def conversations(self) -> Conversations:
        return SqliteConversations(self.connection)

    def close(self) -> None:
        self.connection.close()


class RedactingStores(InMemoryStores):
    """The stores in memory, each wrapped by its scrubbing store.

    The secret is made up and in no value the tests save, so every port
    promise must hold through the wrapper unchanged.
    """

    def __init__(self, folder: Path, clock: FakeClock) -> None:
        super().__init__(folder, clock)
        secret = Secret("anthropic", "made-up-contract-secret-5c1e0a9d4b27f3e8")
        self.redaction = Redaction((secret,), _no_hit)

    def log(self, upcasters: Upcasters) -> EventLog:
        return RedactingEventLog(super().log(upcasters), self.redaction)

    def ledger(self) -> EffectLedger:
        return RedactingEffectLedger(super().ledger(), self.redaction)

    def blobs(self) -> BlobStore:
        return RedactingBlobStore(super().blobs(), self.redaction)

    def inbox(self) -> Inbox:
        return RedactingInbox(super().inbox(), self.redaction)

    def memory(self) -> MemoryStore:
        return RedactingMemoryStore(super().memory(), self.redaction)


def _no_hit(store: str, name: str) -> None:
    raise AssertionError(f"a made-up secret {name} reached the {store}")


type Stores = InMemoryStores | SqliteStores | RedactingStores


@dataclass(frozen=True)
class StoreKind:
    """One kind of store, and how to build it on a folder."""

    make: Callable[[Path, FakeClock], Stores]


KINDS = {
    "in_memory": StoreKind(make=InMemoryStores),
    "sqlite": StoreKind(make=SqliteStores),
    "redacting": StoreKind(make=RedactingStores),
}
