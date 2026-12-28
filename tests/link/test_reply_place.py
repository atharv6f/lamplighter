"""You move where a session's replies and questions go, through the act runner.

The stores are the real SQLite ones on one file, as the service has them,
so the move and the phone's chat pointed at the session are saved in one
transaction with the request.
"""

import asyncio
import logging
import sqlite3
from collections.abc import Coroutine
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryInbox, InMemoryJobLedger
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteConversations,
    SqliteEventLog,
    SqliteOutbox,
)
from lamplighter.app.link import ACTS, ActRunner, LinkContext, RunnerParts, SignalHub
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.app.link.reply_place import ReplyPlaceParts
from lamplighter.core import JobSessions, ReplyPlaces
from lamplighter.core.event_types import (
    READ_VERSION,
    RUN_STARTED,
    SESSION_MOVED,
    SESSION_STARTED,
)
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.ports import (
    Failure,
    NewEvent,
    Outbound,
    side_log_id,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    Place,
    SessionMoveParams,
    Status,
)
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.settings_kit import settings_parts
from tests.sqlite.helpers import opened

LIMIT = 200_000
CHAT = "sess-chat"
OTHER = "sess-other"
HELPER = "sess-helper"
PHONE_CHAT = "chat:4242"
CLIENT = "Made-up Mac app"


async def _no_status() -> Status | Failure:
    raise AssertionError("a move reads no status")


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


@dataclass
class Phone:
    """The made-up phone: whether it is paired, its questions, what it was shown."""

    paired: bool = True
    questions: dict[str, Outbound] = field(default_factory=dict[str, Outbound])
    shown: list[Outbound] = field(default_factory=list[Outbound])
    fails: bool = False

    def chat(self) -> str | None:
        """Give the paired phone's chat, or None while none is paired."""
        return PHONE_CHAT if self.paired else None

    async def show_again(self, question: Outbound) -> Failure | None:
        """Note the question shown again, or fail as a store would."""
        if self.fails:
            return Failure("transient", "none", "The made-up store is down.", "test")
        self.shown.append(question)
        return None


@dataclass
class Bench:
    """The log, the phone's chat, and the runner with the link's own acts."""

    clock: FakeClock
    log: SqliteEventLog
    chats: SqliteConversations
    runner: ActRunner
    phone: Phone
    asked: list[int]

    def save(self, stream: str, kind: str, payload: JsonObject, **more: Any) -> None:
        """Save one made-up event at the end of a stream."""
        held = run(self.log.read(stream, 0))
        assert not isinstance(held, Failure), held
        at = utc_text(self.clock.now())
        event = NewEvent(kind, READ_VERSION.get(kind, 1), payload, at, **more)
        assert not isinstance(run(self.log.append(stream, [event], len(held))), Failure)

    def started(
        self, session_id: str, channel: str = "mac", parent: str | None = None
    ) -> None:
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

    def private_run(self, session_id: str) -> None:
        """Save a private run of the session, which makes it private for good."""
        payload: JsonObject = {
            "config_id": "config-1",
            "code_revision": "0a1b2c3",
            "trigger": "message",
            "attempt": 1,
            "check": {"name": "none"},
            "private": True,
        }
        self.save(session_id, RUN_STARTED, payload, run_id="run-1")

    def moves(self, session_id: str) -> list[JsonObject]:
        """Give the payload of each `session_moved` in the session's side log."""
        found = run(self.log.read(side_log_id(session_id), 0))
        assert not isinstance(found, Failure), found
        return [event.payload for event in found if event.type == SESSION_MOVED]

    def phone_chat_goes_to(self) -> str | None:
        """Give the session the phone's chat now goes to."""
        found = run(self.chats.current("telegram", PHONE_CHAT))
        assert not isinstance(found, Failure), found
        return found

    def point_phone_chat(self, session_id: str) -> None:
        """Point the phone's chat at a session, as a message from it does."""
        assert run(self.chats.set_current("telegram", PHONE_CHAT, session_id)) is None

    def move(self, session_id: str, to: Place, request_id: str | None = None) -> object:
        """Ask for the move, under a new request id unless one is given."""
        if request_id is None:
            self.asked[0] += 1
            request_id = f"req-{self.asked[0]}"
        params = SessionMoveParams(session=session_id, to=to, request_id=request_id)
        return run(self.runner.run("session.move", params, CLIENT))


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    connection: sqlite3.Connection = opened(tmp_path / "state.db")
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    hub = SignalHub()
    chats = SqliteConversations(connection)
    phone = Phone()
    parts = ReplyPlaceParts(
        phone=phone.chat,
        conversations=chats,
        question_of=phone.questions.get,
        show_again=phone.show_again,
    )
    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(LIMIT),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        outbox=SqliteOutbox(connection, clock, LIMIT),
        places=ReplyPlaces(log, JobSessions(InMemoryJobLedger())),
        clock=clock,
        settings=settings_parts(),
        operations=no_long_work(hub),
        own=OwnParts([parts]),
    )
    runner_parts = RunnerParts(
        acts=SqliteActStore(connection, clock, LIMIT),
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=False,
        reading=lambda: False,
        saved=lambda: None,
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    runner = ActRunner(context, runner_parts, ACTS, LEVELS)
    return Bench(clock, log, chats, runner, phone, [0])


def _session(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    session = cast(JsonObject, found)["session"]
    assert isinstance(session, dict), session
    return session


def _refused(found: object, reason: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found
    return found


def _question(session_id: str) -> Outbound:
    return Outbound(
        out_id=f"out-{session_id}",
        session_id=session_id,
        kind="approval_request",
        text="May I tidy the notes folder?",
    )


# A move to the phone.


def test_a_move_is_saved_at_your_request_with_no_second_press(bench: Bench) -> None:
    # The contract counts the request itself as the press.
    bench.started(CHAT)
    params = SessionMoveParams(session=CHAT, to="phone", request_id="req-asked")
    answer = run(bench.runner.run("session.move", params, CLIENT))
    assert _session(answer)["reply_place"] == "phone"


def test_a_move_to_the_phone_saves_the_move_and_points_the_phone_s_chat(
    bench: Bench,
) -> None:
    bench.started(CHAT)
    assert _session(bench.move(CHAT, "phone"))["reply_place"] == "phone"
    assert bench.moves(CHAT) == [
        {"session": CHAT, "to": "phone", "was": "mac", "by": "you"}
    ]
    assert bench.phone_chat_goes_to() == CHAT
    places = ReplyPlaces(bench.log, JobSessions(InMemoryJobLedger()))
    assert run(places.channel_of(CHAT)) == "telegram"


def test_no_phone_paired_refuses_a_move_to_the_phone(bench: Bench) -> None:
    bench.started(CHAT)
    bench.phone.paired = False
    _refused(bench.move(CHAT, "phone"), "phone_not_paired")
    assert bench.moves(CHAT) == []


def test_a_chat_of_a_model_on_this_mac_may_answer_on_your_phone(bench: Bench) -> None:
    bench.started(CHAT)
    bench.private_run(CHAT)
    assert _session(bench.move(CHAT, "phone"))["reply_place"] == "phone"
    assert bench.phone_chat_goes_to() == CHAT


def test_a_session_on_the_phone_moved_there_again_only_points_the_chat(
    bench: Bench,
) -> None:
    bench.started(CHAT, channel="telegram")
    bench.point_phone_chat(OTHER)
    assert _session(bench.move(CHAT, "phone"))["reply_place"] == "phone"
    assert bench.moves(CHAT) == []
    assert bench.phone_chat_goes_to() == CHAT


# A move back to the Mac.


def test_a_move_to_the_mac_points_the_phone_s_chat_at_nothing(bench: Bench) -> None:
    bench.started(CHAT)
    bench.move(CHAT, "phone")
    assert _session(bench.move(CHAT, "mac"))["reply_place"] == "mac"
    assert [move["to"] for move in bench.moves(CHAT)] == ["phone", "mac"]
    assert bench.moves(CHAT)[1]["was"] == "phone"
    assert bench.phone_chat_goes_to() is None


def test_a_move_to_the_mac_leaves_the_phone_s_chat_on_another_session(
    bench: Bench,
) -> None:
    bench.started(CHAT, channel="telegram")
    bench.point_phone_chat(OTHER)
    bench.move(CHAT, "mac")
    assert bench.moves(CHAT) == [
        {"session": CHAT, "to": "mac", "was": "phone", "by": "you"}
    ]
    assert bench.phone_chat_goes_to() == OTHER


def test_a_move_to_the_mac_works_with_no_phone_paired(bench: Bench) -> None:
    bench.started(CHAT, channel="telegram")
    bench.phone.paired = False
    assert _session(bench.move(CHAT, "mac"))["reply_place"] == "mac"
    assert [move["to"] for move in bench.moves(CHAT)] == ["mac"]


# What cannot be moved.


def test_a_helper_is_not_moved_on_its_own(bench: Bench) -> None:
    bench.started(CHAT)
    bench.started(HELPER, parent=CHAT)
    _refused(bench.move(HELPER, "phone"), "bad_request")
    assert bench.moves(HELPER) == []


def test_a_session_that_is_not_there_is_refused(bench: Bench) -> None:
    _refused(bench.move("sess-gone", "mac"), "no_such")


# The question the session waits on.


def test_an_open_question_is_shown_again_after_the_move(bench: Bench) -> None:
    bench.started(CHAT)
    bench.phone.questions[CHAT] = _question(CHAT)
    bench.move(CHAT, "phone")
    assert bench.phone.shown == [_question(CHAT)]


def test_a_repeated_move_gives_its_first_answer_and_shows_nothing_again(
    bench: Bench,
) -> None:
    bench.started(CHAT)
    bench.phone.questions[CHAT] = _question(CHAT)
    first = bench.move(CHAT, "phone", request_id="req-same")
    again = bench.move(CHAT, "phone", request_id="req-same")
    assert again == first
    assert len(bench.moves(CHAT)) == 1
    assert bench.phone.shown == [_question(CHAT)]


def test_a_question_not_shown_again_leaves_the_move_saved(
    bench: Bench, caplog: pytest.LogCaptureFixture
) -> None:
    bench.started(CHAT)
    bench.phone.questions[CHAT] = _question(CHAT)
    bench.phone.fails = True
    with caplog.at_level(logging.WARNING):
        assert _session(bench.move(CHAT, "phone"))["reply_place"] == "phone"
    assert len(bench.moves(CHAT)) == 1
    assert "question was not shown" in caplog.text
