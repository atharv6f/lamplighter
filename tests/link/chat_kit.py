"""A bench for the chat's acts: real SQLite stores on one file, and made-up parts.

The act store, the log and the inbox share one connection, as in the
service, so an act's inbox row and its request are saved in one
transaction, and the handler reads what the act saved.
"""

import asyncio
import sqlite3
from collections.abc import Coroutine, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.fake_images import FakeImagePreparer
from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryJobLedger,
    InMemoryMemoryStore,
)
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteDiskFolderStore,
    SqliteEventLog,
    SqliteInbox,
    SqliteOutbox,
)
from lamplighter.app.comment_delete import NO_HELPERS, CommentDelete
from lamplighter.app.link import (
    ActRow,
    ActRunner,
    Feed,
    FeedParts,
    LinkContext,
    OwnParts,
    RunnerParts,
    SignalHub,
)
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.configs import VersionStores
from lamplighter.app.link.disk_folders import DiskFolderParts
from lamplighter.app.link.files import FileParts
from lamplighter.app.link.folders import FolderParts
from lamplighter.app.link.images import ImageParts
from lamplighter.app.link.wire_deleted import kept_things
from lamplighter.app.link.wire_models import ModelsParts
from lamplighter.app.main import bare_artifact_stores
from lamplighter.core import NO_KEY, JobSessions, ProofsNow, ReplyPlaces, Wake
from lamplighter.core.day_tally import DayCaps, DayCount
from lamplighter.core.event_types import READ_VERSION, SESSION_STARTED
from lamplighter.core.link import (
    LEVELS,
    Challenges,
    Outside,
    ServiceNow,
    is_waiting,
    outside_of,
    status_record,
)
from lamplighter.ports import (
    MOST_FILE_BYTES,
    MOST_PREPARED_BYTES,
    ActChange,
    Event,
    Failure,
    FolderRow,
    NewEvent,
    SessionDelete,
    ThingName,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import Program, Status
from tests.deleted_kit import deleted_chat
from tests.fake_clock import FakeClock
from tests.file_readers import FAKE_READERS
from tests.link.no_operations import no_long_work
from tests.link.settings_kit import settings_parts
from tests.link.test_status_record import FACTS
from tests.link.version_kit import GOOD, put_in_use, version_stores
from tests.no_links import NoLinks
from tests.settings_text import with_local_first, with_only_local
from tests.sqlite.helpers import opened

LIMIT = 200_000
CLIENT = "Made-up Mac app"
# The caps of the made-up day: five dollars, and ten runs.
CAPS = DayCaps(5_000_000, 10)


def run[T](call: Coroutine[Any, Any, T]) -> T:
    """Run one coroutine to its end, on a new loop."""
    return asyncio.run(call)


@dataclass
class MadeUpDay:
    """Today's use, as a test sets it."""

    micro_dollars: int = 0
    runs: int = 0
    caps: DayCaps = CAPS

    async def used(self) -> DayCount | Failure:
        """Give what the test set, as today's count."""
        return DayCount("2026-11-26", self.micro_dollars, self.runs, 0, "UTC")


@dataclass
class MadeUpService:
    """What the service holds now, as a test sets it."""

    safe: bool = False
    # Whether the model on this Mac answers, or None when there is none.
    local_model_up: bool | None = True
    # The models on this Mac whose weights aren't there.
    not_fetched: frozenset[str] = frozenset()
    # A second model on this Mac, which answers.
    second_local_model: bool = False
    woken: list[str] = field(default_factory=list[str])
    # What a strong yes is taken with now: the anchor and the enrolled keys.
    proofs: ProofsNow = NO_KEY
    # Each use of a key counted, by its id and when.
    keys_used: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    # What counting a key's use gives, as the key file's write would.
    key_file_fails: Failure | None = None
    # The folders you made.
    folders: list[FolderRow] = field(default_factory=list[FolderRow])
    # Each session whose lane was asked to stop its run, in order.
    stops_asked: list[str] = field(default_factory=list[str])

    async def status(self) -> Status | Failure:
        """Give a status whose watch says whether each model on this Mac answers."""
        # Phoenix answers: only a model on this Mac counts.
        programs = [Program(name="Phoenix")]
        if self.local_model_up is not None:
            down = None if self.local_model_up else _DOWN
            programs.append(Program(name="Local model first", down_since=down))
        if self.second_local_model:
            programs.append(Program(name="Local model second"))
        return replace(SERVING, programs=tuple(programs))

    async def key_used(self, key_id: str, at: str) -> Failure | None:
        """Count one use of a key, unless the test made the key file fail."""
        if self.key_file_fails is not None:
            return self.key_file_fails
        self.keys_used.append((key_id, at))
        return None


@dataclass
class MadeUpFolders:
    """The service's folders, as a test sets them, with none filed. A FolderStore."""

    service: MadeUpService

    async def all(self) -> tuple[FolderRow, ...] | Failure:
        """Give the folders the test made."""
        return tuple(self.service.folders)

    async def filed(self) -> Mapping[str, str] | Failure:
        """Give no session filed."""
        return {}


class CountingHub(SignalHub):
    """A hub that also counts each time it is told a message started to wait."""

    def __init__(self) -> None:
        """Start with nothing told."""
        super().__init__()
        self.waiting_told = 0

    def waiting_changed(self) -> None:
        """Count it, then tell the watches as the hub does."""
        self.waiting_told += 1
        super().waiting_changed()


_DOWN = "2026-11-26T07:00:00.000Z"
# A status of a service that serves, which a test changes in part.
SERVING = status_record(FACTS, reading=False, results_waiting=0, keep_here=False)


@dataclass
class ChatBench:
    """The stores, the made-up service, and a runner with the acts under test."""

    clock: FakeClock
    log: SqliteEventLog
    inbox: SqliteInbox
    acts: SqliteActStore
    context: LinkContext
    parts: ChatParts
    service: MadeUpService
    day: MadeUpDay
    hub: CountingHub
    connection: sqlite3.Connection

    def runner(self, rows: Mapping[str, ActRow]) -> ActRunner:
        """Give a runner of `rows`, with the safe mode the test set."""
        parts = RunnerParts(
            acts=self.acts,
            challenges=Challenges(self.clock, CountingIds("ch")),
            clock=self.clock,
            safe=self.service.safe,
            reading=lambda: False,
            saved=lambda: None,
            lock=asyncio.Lock(),
            ids=CountingIds("op"),
        )
        return ActRunner(self.context, parts, rows, LEVELS)

    def save(self, stream: str, kind: str, payload: JsonObject, **more: Any) -> Event:
        """Save one made-up event at the end of a stream, and give it back."""
        held = run(self.log.read(stream, 0))
        assert not isinstance(held, Failure), held
        at = utc_text(self.clock.now())
        event = NewEvent(kind, READ_VERSION.get(kind, 1), payload, at, **more)
        appended = run(self.log.append(stream, [event], len(held)))
        assert not isinstance(appended, Failure), appended
        found = run(self.log.read(stream, 0))
        assert not isinstance(found, Failure), found
        return found[-1]

    def started(self, session_id: str, channel: str = "mac") -> None:
        """Begin a made-up chat, as a lane does at its first message."""
        payload: dict[str, JsonValue] = {
            "channel": channel,
            "conversation": session_id,
            "mode": "auto",
        }
        self.save(session_id, SESSION_STARTED, payload)

    def deleted(self, session_id: str, kept_here: bool = False) -> None:
        """Delete a chat, which is then kept."""
        delete = SessionDelete(deleted_chat(session_id, kept_here=kept_here))
        saved = run(self.acts.save(None, ActChange(delete=delete)))
        assert not isinstance(saved, Failure), saved

    def brought_back(self, session_id: str) -> None:
        """Bring a deleted chat back, as it was."""
        back = (ThingName("chat", session_id),)
        saved = run(self.acts.save(None, ActChange(restore=back)))
        assert not isinstance(saved, Failure), saved

    def events(self, stream: str) -> Sequence[Event]:
        """Give every event of a stream."""
        found = run(self.log.read(stream, 0))
        assert not isinstance(found, Failure), found
        return found

    def rows(self) -> list[tuple[str, str, str]]:
        """Give each waiting inbox row's channel, conversation and text."""
        pending = run(self.inbox.pending())
        assert not isinstance(pending, Failure), pending
        return [
            (row.inbound.channel, row.inbound.conversation, row.inbound.text)
            for row in pending
        ]

    def requests(self) -> int:
        """Count the acts the store remembers."""
        (count,) = self.connection.execute(
            "SELECT COUNT(*) FROM act_requests"
        ).fetchone()
        return int(count)


def local_first(bench: ChatBench) -> ChatBench:
    """Give the bench with a model on this Mac as the main one, a paid one after it."""
    return using(bench, with_local_first())


def as_set_up(bench: ChatBench) -> ChatBench:
    """Give the bench as set-up leaves a new Mac: its one model isn't there yet."""
    bench.service.not_fetched = frozenset({"local"})
    return using(bench, with_only_local())


def using(bench: ChatBench, settings: str) -> ChatBench:
    """Give the bench with these settings in use."""
    stores = bench.context.own.get(VersionStores)
    stores.settings.write_text(settings)
    put_in_use(stores)
    return bench


def rows_kept(bench: ChatBench) -> list[bool]:
    """Say of each waiting inbox row whether it is kept on this Mac."""
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure), pending
    return [entry.inbound.kept_here for entry in pending]


def chat_bench(tmp_path: Path) -> ChatBench:
    """Give a bench on a new store file in `tmp_path`, with made-up settings in use."""
    return using(bench_without_a_model(tmp_path), GOOD)


def bench_without_a_model(tmp_path: Path) -> ChatBench:
    """Give a bench as a new Mac is before a first model is chosen."""
    connection = opened(tmp_path / "state.db")
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    inbox = SqliteInbox(connection, LIMIT)
    hub = CountingHub()
    service = MadeUpService()
    day = MadeUpDay()

    async def outside(session_id: str, own: Sequence[Event]) -> Outside:
        return outside_of(own, None)

    async def service_now() -> ServiceNow | Failure:
        # As the service holds it: a session waits while a row of it waits.
        pending = await inbox.pending()
        if isinstance(pending, Failure):
            return pending
        return ServiceNow(
            safe=service.safe,
            waiting=frozenset(
                entry.inbound.conversation for entry in pending if is_waiting(entry)
            ),
            carried=frozenset(),
            proofs=service.proofs.for_questions,
        )

    feed = Feed(
        FeedParts(
            log=log,
            wake=Wake(),
            # Its sleeps end at once: no feed runs here, so an act's wait
            # for the feed ends at its bound.
            clock=FakeClock(),
            outside=outside,
            service_now=service_now,
            folded=lambda: None,
        ),
        0,
    )
    parts = ChatParts(
        wake_lanes=lambda: service.woken.append("lanes"),
        ask_stop=service.stops_asked.append,
        day=day,
        max_record_bytes=LIMIT,
    )
    artifacts = bare_artifact_stores(connection, clock, LIMIT)
    context = LinkContext(
        log=log,
        status=service.status,
        inbox=inbox,
        feed=feed,
        signals=hub,
        ahead=lambda: {},
        outbox=SqliteOutbox(connection, clock, LIMIT),
        places=ReplyPlaces(log, JobSessions(InMemoryJobLedger())),
        clock=clock,
        settings=settings_parts(),
        operations=no_long_work(hub),
        own=OwnParts(
            [
                parts,
                FolderParts(MadeUpFolders(service), NoLinks(), CountingIds("f")),
                DiskFolderParts(SqliteDiskFolderStore(connection)),
                ImageParts(FakeImagePreparer(), InMemoryBlobStore(MOST_PREPARED_BYTES)),
                FileParts(
                    FAKE_READERS,
                    InMemoryBlobStore(MOST_FILE_BYTES),
                ),
                version_stores(tmp_path / "version"),
                ModelsParts(
                    health=dict,
                    down=dict,
                    has_key=lambda _: None,
                    not_fetched=lambda: service.not_fetched,
                ),
                kept_things(
                    connection,
                    InMemoryMemoryStore(),
                    artifacts,
                    CommentDelete(
                        NO_HELPERS, log, SqliteActStore(connection, clock, LIMIT)
                    ),
                    None,
                    tmp_path,
                ),
            ]
        ),
        proofs=lambda: service.proofs,
        key_used=service.key_used,
    )
    acts = SqliteActStore(connection, clock, LIMIT)
    return ChatBench(
        clock, log, inbox, acts, context, parts, service, day, hub, connection
    )
