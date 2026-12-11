"""You change a session's permission mode, through the act runner.

The stores are the real SQLite ones on one file, as the service has them,
so the change is saved in one transaction with its request, and each
helper's change with it.
"""

import asyncio
import sqlite3
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryInbox, InMemoryJobLedger
from lamplighter.adapters.sqlite import SqliteActStore, SqliteEventLog, SqliteOutbox
from lamplighter.app.link import (
    ACTS,
    ActRunner,
    HelloFacts,
    LinkContext,
    LinkService,
    RunnerParts,
    SignalHub,
)
from lamplighter.core import JobSessions, ReplyPlaces
from lamplighter.core.event_types import (
    MODE_CHANGED,
    READ_VERSION,
    SESSION_STARTED,
    TOOL_INTENT,
    TOOL_RESULT,
)
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.ports import (
    USER_MESSAGE,
    ActChange,
    Failure,
    Inbound,
    NewEvent,
    SavedAct,
    Sender,
    inbound_event_id,
    side_log_id,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ClientInfo,
    Confirm,
    LinkHelloParams,
    OwnerFacts,
    PermissionMode,
    PresenceProof,
    SessionSetModeParams,
    Status,
)
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.settings_kit import settings_parts
from tests.sqlite.helpers import opened

LIMIT = 200_000
CHAT = "sess-chat"
HELPER = "sess-helper"
INNER = "sess-inner"
CLIENT = "Made-up Mac app"


async def _no_status() -> Status | Failure:
    raise AssertionError("a change of mode reads no status")


class MeanwhileActs(SqliteActStore):
    """An act store that lets a run save its events just before an act's save."""

    meanwhile: list[Callable[[], Awaitable[None]]]

    def __init__(
        self, connection: sqlite3.Connection, clock: FakeClock, max_record_bytes: int
    ) -> None:
        """Start with nothing to do before a save."""
        super().__init__(connection, clock, max_record_bytes)
        self.meanwhile = []

    async def save(self, act: SavedAct | None, change: ActChange) -> int | Failure:
        """Do each thing a run does meanwhile, once, then save."""
        while self.meanwhile:
            await self.meanwhile.pop(0)()
        return await super().save(act, change)


@dataclass
class Bench:
    """The log, the inbox, and the runner with the link's own acts."""

    clock: FakeClock
    log: SqliteEventLog
    inbox: InMemoryInbox
    runner: ActRunner
    acts: MeanwhileActs
    context: LinkContext
    asked: list[int]

    def save(self, stream: str, kind: str, payload: JsonObject, **more: Any) -> None:
        """Save one made-up event at the end of a stream."""
        run(self.saved(stream, kind, payload, **more))

    async def saved(
        self, stream: str, kind: str, payload: JsonObject, **more: Any
    ) -> None:
        """Save one made-up event at the end of a stream, from a running loop."""
        held = await self.log.read(stream, 0)
        assert not isinstance(held, Failure), held
        at = utc_text(self.clock.now())
        event = NewEvent(kind, READ_VERSION.get(kind, 1), payload, at, **more)
        appended = await self.log.append(stream, [event], len(held))
        assert not isinstance(appended, Failure), appended

    def started(
        self, session_id: str, mode: str | None, parent: str | None = None
    ) -> None:
        """Begin a session in a mode, as a helper of `parent` when one is named."""
        payload: dict[str, JsonValue] = {
            "channel": "mac",
            "conversation": session_id,
            "mode": mode,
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

    def helper_call(self, parent: str, child: str, call_id: str = "call-1") -> None:
        """Save the call of `parent` that starts the helper `child`."""
        payload: JsonObject = {"call_id": call_id, "sub_run": {"child": child}}
        self.save(parent, TOOL_INTENT, payload, run_id="run-1")

    def helper_done(self, parent: str, call_id: str = "call-1") -> None:
        """Save the result of the call that started a helper."""
        payload: JsonObject = {"call_id": call_id, "text": "Found it."}
        self.save(parent, TOOL_RESULT, payload, run_id="run-1")

    def read_outside(self, session_id: str) -> None:
        """Save a message whose words are not yours: the session read outside text."""
        run(self.outside_text(session_id))

    async def outside_text(self, session_id: str) -> None:
        """Save the message with outside text, from a running loop."""
        payload: JsonObject = {"text": "A forwarded note.", "outside": True}
        own_id = inbound_event_id("mac", f"{session_id}-forwarded")
        await self.saved(
            session_id, USER_MESSAGE, payload, run_id="run-1", event_id=own_id
        )

    def waiting(self, session_id: str) -> None:
        """Put a first message in the inbox, which no run has taken yet."""
        now = utc_text(self.clock.now())
        row = Inbound(
            channel="mac",
            native_id="n-1",
            conversation=session_id,
            sender=Sender(id="owner", verified=True),
            kind="message",
            text="Tidy the notes.",
            sent_at=now,
            received_at=now,
        )
        assert not isinstance(run(self.inbox.accept(row)), Failure)

    def changes(self, session_id: str) -> list[JsonObject]:
        """Give the payload of each `mode_changed` in the session's side log."""
        found = run(self.log.read(side_log_id(session_id), 0))
        assert not isinstance(found, Failure), found
        return [event.payload for event in found if event.type == MODE_CHANGED]

    def set_mode(
        self, session_id: str, mode: PermissionMode, confirm: Confirm | None = None
    ) -> object:
        """Ask for the change, under a new request id unless it confirms one."""
        if confirm is None:
            self.asked[0] += 1
        params = SessionSetModeParams(
            session=session_id,
            mode=mode,
            request_id=f"req-{self.asked[0]}",
            confirm=confirm,
        )
        return run(self.runner.run("session.set_mode", params, CLIENT))


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    connection: sqlite3.Connection = opened(tmp_path / "state.db")
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    inbox = InMemoryInbox(LIMIT)
    hub = SignalHub()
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
    )
    acts = MeanwhileActs(connection, clock, LIMIT)
    parts = RunnerParts(
        acts=acts,
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=False,
        reading=lambda: False,
        saved=lambda: None,
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    runner = ActRunner(context, parts, ACTS, LEVELS)
    return Bench(clock, log, inbox, runner, acts, context, [0])


def _answer(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    return cast(JsonObject, found)


def _session(found: object) -> JsonObject:
    session = _answer(found)["session"]
    assert isinstance(session, dict), session
    return session


def _refused(found: object, reason: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found
    return found


def _lines(refused: Refusal) -> list[str]:
    assert refused.challenge is not None
    return [line.text for line in refused.challenge.statement]


# How much a yes each move takes.


def test_a_tighter_mode_is_saved_at_once_by_you(bench: Bench) -> None:
    bench.started(CHAT, "auto")
    assert _session(bench.set_mode(CHAT, "read_only"))["mode"] == "read_only"
    assert bench.changes(CHAT) == [
        {
            "session": CHAT,
            "to": "read_only",
            "was": "auto",
            "by": "you",
            "client": CLIENT,
        }
    ]


def test_the_same_mode_saves_no_change(bench: Bench) -> None:
    bench.started(CHAT, "ask")
    assert _session(bench.set_mode(CHAT, "ask"))["mode"] == "ask"
    assert bench.changes(CHAT) == []


def test_a_looser_mode_asks_for_a_press_first(bench: Bench) -> None:
    bench.started(CHAT, "read_only")
    refused = _refused(bench.set_mode(CHAT, "ask"), "confirmation_needed")
    assert refused.challenge is not None and refused.challenge.level == "press"
    assert _lines(refused) == ["Change this session's mode from read only to ask."]
    assert bench.changes(CHAT) == []
    pressed = Confirm(challenge=refused.challenge.id)
    assert _session(bench.set_mode(CHAT, "ask", pressed))["mode"] == "ask"
    assert [change["to"] for change in bench.changes(CHAT)] == ["ask"]


def test_auto_in_a_session_that_read_outside_text_asks_for_presence(
    bench: Bench,
) -> None:
    bench.started(CHAT, "ask")
    bench.read_outside(CHAT)
    refused = _refused(bench.set_mode(CHAT, "auto"), "confirmation_needed")
    assert refused.challenge is not None
    assert (refused.challenge.level, refused.challenge.why) == ("strong", "adds_power")
    pressed = Confirm(challenge=refused.challenge.id)
    _refused(bench.set_mode(CHAT, "auto", pressed), "proof_refused")
    assert bench.changes(CHAT) == []
    proof = PresenceProof(by="touch_id")
    shown = Confirm(challenge=refused.challenge.id, proof=proof)
    assert _session(bench.set_mode(CHAT, "auto", shown))["mode"] == "auto"


def test_ask_in_a_session_that_read_outside_text_is_a_press(bench: Bench) -> None:
    bench.started(CHAT, "read_only")
    bench.read_outside(CHAT)
    refused = _refused(bench.set_mode(CHAT, "ask"), "confirmation_needed")
    assert refused.challenge is not None and refused.challenge.level == "press"


def test_a_challenge_for_a_mode_that_moved_since_is_gone(bench: Bench) -> None:
    bench.started(CHAT, "ask")
    refused = _refused(bench.set_mode(CHAT, "auto"), "confirmation_needed")
    assert refused.challenge is not None
    bench.set_mode(CHAT, "read_only")
    pressed = Confirm(challenge=refused.challenge.id)
    # The confirmation repeats the first request, under its id.
    bench.asked[0] -= 1
    _refused(bench.set_mode(CHAT, "auto", pressed), "challenge_gone")
    assert [change["to"] for change in bench.changes(CHAT)] == ["read_only"]


def test_outside_text_saved_during_a_looser_move_stops_it(bench: Bench) -> None:
    # The run's save lands after the handler read the helper, before the
    # act's save: the press it was asked with no longer fits.
    bench.started(CHAT, "ask")
    bench.helper_call(CHAT, HELPER)
    bench.started(HELPER, "ask", parent=CHAT)
    refused = _refused(bench.set_mode(CHAT, "auto"), "confirmation_needed")
    assert refused.challenge is not None and refused.challenge.level == "press"
    bench.acts.meanwhile.append(lambda: bench.outside_text(HELPER))
    pressed = Confirm(challenge=refused.challenge.id)
    bench.asked[0] -= 1
    _refused(bench.set_mode(CHAT, "auto", pressed), "challenge_gone")
    assert bench.changes(CHAT) == [] and bench.changes(HELPER) == []
    again = _refused(bench.set_mode(CHAT, "auto"), "confirmation_needed")
    assert again.challenge is not None and again.challenge.level == "strong"


def test_a_tighter_move_is_saved_while_its_run_saves_meanwhile(bench: Bench) -> None:
    bench.started(CHAT, "auto")
    bench.acts.meanwhile.append(lambda: bench.outside_text(CHAT))
    assert _session(bench.set_mode(CHAT, "ask"))["mode"] == "ask"
    assert [change["to"] for change in bench.changes(CHAT)] == ["ask"]


def test_a_second_change_of_a_waiting_session_starts_from_the_first(
    bench: Bench,
) -> None:
    bench.waiting(CHAT)
    bench.set_mode(CHAT, "read_only")
    refused = _refused(bench.set_mode(CHAT, "ask"), "confirmation_needed")
    assert _lines(refused) == ["Change this session's mode from read only to ask."]


def test_the_change_names_the_client_that_greeted_the_link(bench: Bench) -> None:
    # The link offers the modes here though it does not list them yet.
    facts = HelloFacts(
        role="trial",
        code_revision="0a1b2c3",
        owner=lambda: OwnerFacts(zone=None, phone_paired=False),
        other_version="The service runs a different version of this program.",
    )
    service = LinkService(bench.context, facts, ("link", "modes"), bench.runner)
    hello = LinkHelloParams(protocols=(1,), client=ClientInfo(name=CLIENT, version="1"))
    bench.started(CHAT, "auto")

    async def scene() -> object:
        connection = service.connect()
        assert not isinstance(await connection.hello(hello), Refusal)
        asked = {"session": CHAT, "mode": "ask", "request_id": "req-link"}
        return await connection.act("session.set_mode", asked)

    _answer(run(scene()))
    assert [change["client"] for change in bench.changes(CHAT)] == [CLIENT]


# Which sessions it reaches.


def test_a_helper_at_work_changes_with_its_parent(bench: Bench) -> None:
    bench.started(CHAT, "auto")
    bench.helper_call(CHAT, HELPER)
    bench.started(HELPER, "auto", parent=CHAT)
    bench.set_mode(CHAT, "read_only")
    assert bench.changes(HELPER) == [
        {
            "session": HELPER,
            "to": "read_only",
            "was": "auto",
            "by": "parent",
            "client": CLIENT,
        }
    ]


def test_a_helper_s_own_helper_changes_too(bench: Bench) -> None:
    bench.started(CHAT, "auto")
    bench.helper_call(CHAT, HELPER)
    bench.started(HELPER, "auto", parent=CHAT)
    bench.helper_call(HELPER, INNER)
    bench.started(INNER, "auto", parent=HELPER)
    bench.set_mode(CHAT, "ask")
    assert [change["by"] for change in bench.changes(INNER)] == ["parent"]


def test_a_helper_that_reported_keeps_its_mode(bench: Bench) -> None:
    bench.started(CHAT, "auto")
    bench.helper_call(CHAT, HELPER)
    bench.started(HELPER, "auto", parent=CHAT)
    bench.helper_done(CHAT)
    bench.set_mode(CHAT, "read_only")
    assert bench.changes(HELPER) == []


def test_a_helper_that_read_outside_text_makes_auto_strong(bench: Bench) -> None:
    bench.started(CHAT, "ask")
    bench.helper_call(CHAT, HELPER)
    bench.started(HELPER, "ask", parent=CHAT)
    bench.read_outside(HELPER)
    refused = _refused(bench.set_mode(CHAT, "auto"), "confirmation_needed")
    assert refused.challenge is not None and refused.challenge.level == "strong"
    assert _lines(refused) == [
        "Change this session's mode from ask to auto.",
        "1 helper at work changes to auto too.",
    ]


def test_a_helper_whose_first_event_is_not_saved_is_left_to_its_start(
    bench: Bench,
) -> None:
    # Its lane gives it its parent's mode when it starts.
    bench.started(CHAT, "auto")
    bench.helper_call(CHAT, HELPER)
    assert _session(bench.set_mode(CHAT, "read_only"))["mode"] == "read_only"
    assert bench.changes(HELPER) == []


def test_a_helper_s_own_mode_is_not_yours_to_set(bench: Bench) -> None:
    bench.started(CHAT, "auto")
    bench.helper_call(CHAT, HELPER)
    bench.started(HELPER, "auto", parent=CHAT)
    refused = _refused(bench.set_mode(HELPER, "read_only"), "bad_request")
    assert refused.message.text == (
        "A helper takes the mode of the session that started it."
    )
    assert bench.changes(HELPER) == []


def test_a_session_that_is_not_there_is_no_such(bench: Bench) -> None:
    _refused(bench.set_mode(CHAT, "read_only"), "no_such")


def test_a_session_whose_message_waits_keeps_the_change_for_its_start(
    bench: Bench,
) -> None:
    bench.waiting(CHAT)
    assert _session(bench.set_mode(CHAT, "read_only"))["mode"] == "read_only"
    assert [change["was"] for change in bench.changes(CHAT)] == ["auto"]
