"""You name a session and file it in a folder, through the act runner.

The stores are the real SQLite ones on one file, as the service has them.
What a client then sees of the session is read back through the fold.
"""

import asyncio
import sqlite3
from collections.abc import Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryInbox, InMemoryJobLedger
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteEventLog,
    SqliteFolderStore,
    SqliteOutbox,
)
from lamplighter.app.link import ACTS, ActRunner, LinkContext, RunnerParts, SignalHub
from lamplighter.app.link.folders import FolderParts
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.app.link.session_now import session_now
from lamplighter.core import JobSessions, ReplyPlaces
from lamplighter.core.event_types import READ_VERSION, SESSION_NAMED, SESSION_STARTED
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.ports import (
    Failure,
    Inbound,
    NewEvent,
    Sender,
    side_log_id,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    FolderCreateParams,
    SessionFileParams,
    SessionRenameParams,
    Status,
)
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.settings_kit import settings_parts
from tests.sqlite.helpers import opened

LIMIT = 200_000
CHAT = "sess-chat"
CLIENT = "Made-up Mac app"


async def _no_status() -> Status | Failure:
    raise AssertionError("naming a session reads no status")


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


@dataclass
class Bench:
    """The log, the inbox, and the runner with the link's own acts."""

    clock: FakeClock
    log: SqliteEventLog
    inbox: InMemoryInbox
    runner: ActRunner
    context: LinkContext
    asked: list[int]

    def started(self, session_id: str) -> None:
        """Begin a made-up chat on the Mac."""
        payload: JsonObject = {
            "channel": "mac",
            "conversation": session_id,
            "mode": "auto",
        }
        at = utc_text(self.clock.now())
        event = NewEvent(SESSION_STARTED, READ_VERSION[SESSION_STARTED], payload, at)
        assert not isinstance(run(self.log.append(session_id, [event], 0)), Failure)

    def waiting(self, session_id: str) -> None:
        """Put a first message in the inbox, which no run has taken yet."""
        now = utc_text(self.clock.now())
        row = Inbound(
            channel="mac",
            native_id="n-1",
            conversation=session_id,
            sender=Sender(id="owner", verified=True),
            kind="message",
            text="Plan the trip.",
            sent_at=now,
            received_at=now,
        )
        assert not isinstance(run(self.inbox.accept(row)), Failure)

    def named(self, session_id: str) -> list[JsonObject]:
        """Give the payload of each `session_named` in the session's side log."""
        found = run(self.log.read(side_log_id(session_id), 0))
        assert not isinstance(found, Failure), found
        return [event.payload for event in found if event.type == SESSION_NAMED]

    def shown(self, session_id: str) -> records.Session:
        """Give the session as a client is shown it now."""
        head = run(self.log.head())
        assert not isinstance(head, Failure)
        found = run(session_now(self.context, session_id, head))
        assert found is not None and not isinstance(found, Failure), found
        return found.session

    def act(self, call: str, params: object) -> object:
        """Run one act as the Mac app."""
        return run(self.runner.run(call, params, CLIENT))

    def request(self) -> str:
        """Give a new request id."""
        self.asked[0] += 1
        return f"req-{self.asked[0]}"

    def rename(self, session_id: str, name: str | None) -> object:
        """Name a session, or take its name away, under a new request id."""
        params = SessionRenameParams(
            session=session_id, name=name, request_id=self.request()
        )
        return self.act("session.rename", params)

    def file(self, session_id: str, folder: str | None) -> object:
        """File a session, or take it out, under a new request id."""
        params = SessionFileParams(
            session=session_id, folder=folder, request_id=self.request()
        )
        return self.act("session.file", params)

    def folder(self, name: str) -> str:
        """Make a folder and give its id."""
        params = FolderCreateParams(name=name, request_id=self.request())
        made = cast(JsonObject, self.act("folder.create", params))
        folder = made["folder"]
        assert isinstance(folder, dict) and isinstance(folder["id"], str)
        return folder["id"]


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    connection: sqlite3.Connection = opened(tmp_path / "state.db")
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    inbox = InMemoryInbox(LIMIT)
    hub = SignalHub()
    folders = FolderParts(store=SqliteFolderStore(connection), ids=CountingIds("f"))
    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=inbox,
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        outbox=SqliteOutbox(connection, clock, LIMIT),
        places=ReplyPlaces(log, JobSessions(InMemoryJobLedger())),
        clock=clock,
        settings=settings_parts(),
        operations=no_long_work(hub),
        own=OwnParts([folders]),
    )
    parts = RunnerParts(
        acts=SqliteActStore(connection, clock, LIMIT),
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=False,
        reading=lambda: False,
        saved=lambda: None,
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    runner = ActRunner(context, parts, ACTS, LEVELS)
    return Bench(clock, log, inbox, runner, context, [0])


def _at_pos(found: object, bench: Bench) -> None:
    assert isinstance(found, dict), found
    assert found["at_pos"] == run(bench.log.head())


def _refused(found: object, reason: str) -> None:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found


# Naming.


def test_a_name_is_saved_alone_and_shown(bench: Bench) -> None:
    bench.started(CHAT)
    _at_pos(bench.rename(CHAT, "  Trip plans "), bench)
    assert bench.named(CHAT) == [{"session": CHAT, "name": "Trip plans"}]
    assert bench.shown(CHAT).name == "Trip plans"


def test_a_name_taken_away_is_a_null_name(bench: Bench) -> None:
    bench.started(CHAT)
    bench.rename(CHAT, "Trip plans")
    bench.rename(CHAT, None)
    assert bench.named(CHAT)[-1] == {"session": CHAT, "name": None}
    assert bench.shown(CHAT).name is None


def test_the_same_name_saves_nothing(bench: Bench) -> None:
    bench.started(CHAT)
    bench.rename(CHAT, "Trip plans")
    _at_pos(bench.rename(CHAT, "Trip plans"), bench)
    bench.rename(CHAT, None)
    bench.rename(CHAT, None)
    assert len(bench.named(CHAT)) == 2


@pytest.mark.parametrize("name", ["", "  ", "Two\nlines", "n" * 201])
def test_a_name_that_is_no_name_is_refused(bench: Bench, name: str) -> None:
    bench.started(CHAT)
    _refused(bench.rename(CHAT, name), "bad_request")
    assert bench.named(CHAT) == []


def test_a_session_whose_message_waits_is_named_before_it_begins(
    bench: Bench,
) -> None:
    bench.waiting(CHAT)
    bench.rename(CHAT, "Trip plans")
    assert bench.shown(CHAT).name == "Trip plans"
    bench.started(CHAT)
    assert bench.shown(CHAT).name == "Trip plans"


def test_a_session_that_is_not_there_is_not_named(bench: Bench) -> None:
    _refused(bench.rename("sess-gone", "Trip plans"), "no_such")
    assert bench.named("sess-gone") == []


# Filing.


def test_a_session_is_filed_and_shown_in_its_folder(bench: Bench) -> None:
    bench.started(CHAT)
    trips = bench.folder("Trips")
    _at_pos(bench.file(CHAT, trips), bench)
    assert bench.named(CHAT) == [{"session": CHAT, "folder": trips}]
    assert bench.shown(CHAT).folder == trips


def test_a_session_taken_out_of_its_folder_keeps_its_name(bench: Bench) -> None:
    bench.started(CHAT)
    trips = bench.folder("Trips")
    bench.rename(CHAT, "Trip plans")
    bench.file(CHAT, trips)
    bench.file(CHAT, None)
    shown = bench.shown(CHAT)
    assert (shown.name, shown.folder) == ("Trip plans", None)


def test_a_name_leaves_the_folder_as_it_was(bench: Bench) -> None:
    bench.started(CHAT)
    trips = bench.folder("Trips")
    bench.file(CHAT, trips)
    bench.rename(CHAT, "Trip plans")
    assert bench.shown(CHAT).folder == trips


def test_the_same_folder_saves_nothing(bench: Bench) -> None:
    bench.started(CHAT)
    trips = bench.folder("Trips")
    bench.file(CHAT, trips)
    bench.file(CHAT, trips)
    bench.file(CHAT, None)
    bench.file(CHAT, None)
    assert len(bench.named(CHAT)) == 2


def test_a_folder_that_is_not_there_is_refused(bench: Bench) -> None:
    bench.started(CHAT)
    _refused(bench.file(CHAT, "f-gone"), "no_such")
    assert bench.named(CHAT) == []


def test_a_session_that_is_not_there_is_not_filed(bench: Bench) -> None:
    trips = bench.folder("Trips")
    _refused(bench.file("sess-gone", trips), "no_such")


def test_a_repeated_filing_gives_its_first_answer(bench: Bench) -> None:
    bench.started(CHAT)
    trips = bench.folder("Trips")
    params = SessionFileParams(session=CHAT, folder=trips, request_id="req-same")
    bench.act("session.file", params)
    bench.file(CHAT, None)
    # The repeat answers at the log's head now, and files nothing again.
    _at_pos(bench.act("session.file", params), bench)
    assert bench.shown(CHAT).folder is None
    assert len(bench.named(CHAT)) == 2
