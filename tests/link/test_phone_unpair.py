"""Unpairing through the act runner: the owner file, then the moves, with the request.

The stores are the real SQLite ones on one file, as the service has them,
so the moves and the phone's chat pointed at nothing are saved in one
transaction with the request.
"""

import asyncio
import dataclasses
import sqlite3
from collections.abc import Awaitable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryInbox, InMemoryJobLedger
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteConversations,
    SqliteEventLog,
    SqliteOutbox,
)
from lamplighter.adapters.telegram import conversation_of
from lamplighter.app.link import (
    ACTS,
    MARKS,
    ActRunner,
    LinkContext,
    RunnerParts,
    SignalHub,
)
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.app.link.phone import phone_mark, phone_now
from lamplighter.app.link.wire_phone import PhoneLinkParts
from lamplighter.app.owner import Owner, read_owner
from lamplighter.core import Held, JobSessions, ReplyPlaces
from lamplighter.core.event_types import READ_VERSION, SESSION_MOVED, SESSION_STARTED
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.ports import (
    Event,
    EventLog,
    Failure,
    NewEvent,
    SavedAct,
    Secret,
    SessionInfo,
    SessionState,
    side_log_id,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import PhoneUnpairParams, Status
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.settings_kit import settings_parts
from tests.sqlite.helpers import opened
from tests.test_phone_desk import TOKEN, Desk
from tests.test_phone_pairing import CODE, OWNER

LIMIT = 200_000
PAIRED_AT = "2026-12-01T08:00:00.000Z"
PHONE_CHAT = conversation_of(OWNER)
# Made-up sessions: begun on the phone, begun at the Mac, begun at the Mac
# and moved to the phone, and a helper of the first.
ON_PHONE = "sess-phone"
ON_MAC = "sess-mac"
MOVED = "sess-moved"
HELPER = "sess-helper"


async def _no_status() -> Status | Failure:
    raise AssertionError("an unpairing reads no status")


def run[T](call: Awaitable[T]) -> T:
    async def awaited() -> T:
        return await call

    return asyncio.run(awaited())


class SessionsFail:
    """The log, whose sessions or reads a test can make fail. Satisfies EventLog."""

    def __init__(self, inner: EventLog) -> None:
        self.inner = inner
        self.fails = False
        self.reads_fail = False

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        return await self.inner.append(session_id, events, expected_seq)

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        if self.reads_fail:
            return Failure("unavailable", "none", "made up: the drive", "test")
        return await self.inner.read(session_id, after_seq)

    async def sessions(
        self, state: SessionState | None
    ) -> tuple[SessionInfo, ...] | Failure:
        if self.fails:
            return Failure("unavailable", "none", "made up: the drive", "test")
        return await self.inner.sessions(state)

    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        return await self.inner.tail(after_pos, limit)

    async def head(self) -> int | Failure:
        return await self.inner.head()

    async def session_of_run(self, run_id: str) -> str | None | Failure:
        return await self.inner.session_of_run(run_id)


@dataclass
class Bench:
    """The log, the phone's chat, the desk, and the runner with the link's acts."""

    folder: Path
    clock: FakeClock
    log: SqliteEventLog
    listing: SessionsFail
    chats: SqliteConversations
    acts: SqliteActStore
    desk: Desk
    context: LinkContext
    runner: ActRunner

    def save(self, stream: str, kind: str, payload: JsonObject) -> None:
        """Save one made-up event at the end of a stream."""
        held = run(self.log.read(stream, 0))
        assert not isinstance(held, Failure), held
        at = utc_text(self.clock.now())
        event = NewEvent(kind, READ_VERSION.get(kind, 1), payload, at)
        assert not isinstance(run(self.log.append(stream, [event], len(held))), Failure)

    def started(self, session_id: str, channel: str, parent: str | None = None) -> None:
        """Begin a session from a message on a channel, as a helper of `parent`."""
        payload: dict[str, JsonValue] = {
            "channel": channel,
            "conversation": session_id,
            "mode": "auto",
        }
        if parent is not None:
            payload["parent"] = {
                "session_id": parent,
                "run_id": "run-1",
                "intent_seq": 2,
                "kind": "explorer",
                "depth": 1,
            }
        self.save(session_id, SESSION_STARTED, payload)

    def moves(self, session_id: str) -> list[JsonObject]:
        """Give the payload of each `session_moved` in the session's side log."""
        found = run(self.log.read(side_log_id(session_id), 0))
        assert not isinstance(found, Failure), found
        return [event.payload for event in found if event.type == SESSION_MOVED]

    def phone_chat_goes_to(self) -> str | None:
        """Give the session the old phone's chat now goes to."""
        found = run(self.chats.current("telegram", PHONE_CHAT))
        assert not isinstance(found, Failure), found
        return found

    def unpair(self, request_id: str = "req-unpair") -> object:
        """Ask as the app does: the contract counts the request as the press."""
        params = PhoneUnpairParams(request_id=request_id)
        return run(self.runner.run("phone.unpair", params, "app"))


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    connection: sqlite3.Connection = opened(tmp_path / "state.db")
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    listing = SessionsFail(log)
    hub = SignalHub()
    chats = SqliteConversations(connection)
    owner = Owner(telegram_user_id=OWNER, phone_paired_at=PAIRED_AT)
    desk = Desk(tmp_path, owner, paired=True)
    phone = PhoneLinkParts(desk.desk, Held[Secret | None](TOKEN), lambda: "id-1")
    context = LinkContext(
        log=listing,
        status=_no_status,
        inbox=InMemoryInbox(LIMIT),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        outbox=SqliteOutbox(connection, clock, LIMIT),
        places=ReplyPlaces(listing, JobSessions(InMemoryJobLedger())),
        clock=clock,
        settings=dataclasses.replace(settings_parts(), held=desk.settings),
        operations=no_long_work(hub),
        own=OwnParts([phone]),
    )
    acts = SqliteActStore(connection, clock, LIMIT)
    runner_parts = RunnerParts(
        acts=acts,
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=False,
        reading=lambda: False,
        saved=lambda: None,
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    runner = ActRunner(context, runner_parts, ACTS, LEVELS)
    made = Bench(tmp_path, clock, log, listing, chats, acts, desk, context, runner)
    made.started(ON_PHONE, "telegram")
    made.started(ON_MAC, "mac")
    made.started(MOVED, "mac")
    moved: JsonObject = {"session": MOVED, "to": "phone", "was": "mac", "by": "you"}
    made.save(side_log_id(MOVED), SESSION_MOVED, moved)
    made.started(HELPER, "telegram", parent=ON_PHONE)
    assert run(chats.set_current("telegram", PHONE_CHAT, ON_PHONE)) is None
    return made


def _answer(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    return cast(JsonObject, found)


def _unpaired(session_id: str) -> JsonObject:
    return {"session": session_id, "to": "mac", "was": "phone", "by": "unpaired"}


def test_an_unpairing_writes_no_phone_and_moves_each_phone_session_to_the_mac(
    bench: Bench,
) -> None:
    answer = _answer(bench.unpair())
    assert answer["at_pos"] == run(bench.log.head())
    assert read_owner(bench.folder) == Owner()
    assert bench.desk.settings.get() == Owner()
    assert bench.moves(ON_PHONE) == [_unpaired(ON_PHONE)]
    assert bench.moves(MOVED)[1:] == [_unpaired(MOVED)]
    # A session at the Mac stays; a helper goes where its parent goes.
    assert bench.moves(ON_MAC) == [] and bench.moves(HELPER) == []
    places = ReplyPlaces(bench.log, JobSessions(InMemoryJobLedger()))
    for session_id in (ON_PHONE, MOVED, HELPER):
        assert run(places.channel_of(session_id)) == "mac"
    # The old phone's chat points at nothing, and is read no more.
    assert bench.phone_chat_goes_to() is None
    assert bench.desk.line.channel is None
    found = run(bench.acts.find("req-unpair"))
    assert isinstance(found, SavedAct)


def test_an_unpairing_ends_a_pairing_open_now_and_moves_the_mark(bench: Bench) -> None:
    bench.desk.desk.open_pairing(CODE, TOKEN)
    before = phone_mark(phone_now(bench.context))
    changes = bench.desk.changes
    _answer(bench.unpair())
    assert bench.desk.desk.pairing.now() is None
    after = run(MARKS["phone"](bench.context))
    assert after == phone_mark(phone_now(bench.context)) != before
    assert bench.desk.changes == changes + 1


def test_a_repeat_after_a_kill_between_writes_the_same_file_and_saves_the_moves(
    bench: Bench,
) -> None:
    # Killed after the file was written: no phone is paired, no move saved.
    assert bench.desk.desk.unpair() is None
    _answer(bench.unpair())
    assert read_owner(bench.folder) == Owner()
    assert bench.moves(ON_PHONE) == [_unpaired(ON_PHONE)]
    # The old account is no longer known, so its chat is left as it was.
    assert bench.phone_chat_goes_to() == ON_PHONE


def test_a_second_unpairing_moves_nothing_again(bench: Bench) -> None:
    _answer(bench.unpair("req-first"))
    _answer(bench.unpair("req-second"))
    assert bench.moves(ON_PHONE) == [_unpaired(ON_PHONE)]


def test_an_owner_file_that_cannot_be_written_changes_nothing(bench: Bench) -> None:
    bench.desk.fail_write = True
    found = bench.unpair()
    assert isinstance(found, Failure), found
    assert bench.desk.settings.get().telegram_user_id == OWNER
    assert bench.moves(ON_PHONE) == []
    assert run(bench.acts.find("req-unpair")) is None
    assert bench.desk.line.channel is not None


def test_a_log_that_fails_after_the_write_says_the_unpairing_is_done(
    bench: Bench,
) -> None:
    bench.listing.fails = True
    found = bench.unpair()
    assert isinstance(found, Failure) and found.effect == "done"
    assert read_owner(bench.folder) == Owner()
    assert bench.moves(ON_PHONE) == []
    # Its repeat saves the moves.
    bench.listing.fails = False
    _answer(bench.unpair())
    assert bench.moves(ON_PHONE) == [_unpaired(ON_PHONE)]


def test_a_session_whose_place_cannot_be_read_fails_the_unpairing_as_done(
    bench: Bench,
) -> None:
    bench.listing.reads_fail = True
    found = bench.unpair()
    assert isinstance(found, Failure) and found.effect == "done"
    assert bench.moves(ON_PHONE) == []
