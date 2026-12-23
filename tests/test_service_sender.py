"""The service's sender: each session's messages to its own channel, in order."""

import asyncio
import dataclasses
import hashlib
import logging
from collections.abc import AsyncGenerator, Coroutine
from dataclasses import dataclass, field

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryEventLog,
    InMemoryJobLedger,
    InMemoryOutbox,
)
from lamplighter.core.event_types import (
    PRIVACY_CHANGED,
    READ_VERSION,
    SESSION_STARTED,
)
from lamplighter.core.job_sessions import JobSessions
from lamplighter.core.reply_places import ReplyPlaces
from lamplighter.core.sender import HELD_PRIVATE, Sender, SenderParts
from lamplighter.ports import (
    RUN_STARTED,
    Capabilities,
    Channel,
    DeliveryReceipt,
    EventLog,
    Failure,
    FailureKind,
    Inbound,
    JsonObject,
    NewEvent,
    Outbound,
    OutboxRow,
    service_session_id,
    side_log_id,
    utc_text,
)
from tests.fake_clock import START, FakeClock
from tests.loop_kit import MAX_RECORD_BYTES

PHONE = Capabilities(buttons=True, edits=True, leaves_mac=True)
SCREEN = Capabilities(buttons=False, edits=False, leaves_mac=False)
TG = "sess-telegram"
# A made-up channel the service pushes to, besides the phone.
SCREEN_CHANNEL = "screen"
SCREEN_CHAT = "sess-screen"


@dataclass
class Shown:
    """A channel that shows what it is sent, or answers with the failures given."""

    capabilities: Capabilities
    answers: list[Failure] = field(default_factory=lambda: [])
    sent: list[Outbound] = field(default_factory=lambda: [])

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        if self.answers:
            return self.answers.pop(0)
        self.sent.append(out)
        return DeliveryReceipt(at=utc_text(START))

    def receive(self) -> AsyncGenerator[Inbound]:
        return _nothing()

    async def ack(self, native_id: str) -> None:
        del native_id

    async def show_progress(self, run_id: str, text: str) -> None:
        del run_id, text

    def texts(self) -> list[str]:
        return [out.text for out in self.sent]


def oid(session_id: str, text: str) -> str:
    return hashlib.sha256(f"{session_id} {text}".encode()).hexdigest()


def failed(kind: FailureKind, retry_after_ms: int | None = None) -> Failure:
    return Failure(
        kind=kind,
        effect="none",
        message=f"Made-up {kind} answer.",
        source="test",
        retry_after_ms=retry_after_ms,
    )


@dataclass
class World:
    clock: FakeClock = field(default_factory=FakeClock)
    phone: Shown = field(default_factory=lambda: Shown(PHONE))
    screen: Shown | None = field(default_factory=lambda: Shown(SCREEN))

    def __post_init__(self) -> None:
        self.log: EventLog = InMemoryEventLog({}, MAX_RECORD_BYTES)
        self.outbox = InMemoryOutbox(self.clock, MAX_RECORD_BYTES)
        self.parts = SenderParts(
            outbox=self.outbox,
            log=self.log,
            clock=self.clock,
            channels=ReplyPlaces(self.log, JobSessions(InMemoryJobLedger())),
            pick=self.pick,
        )
        self.sender = Sender(self.parts)

    def pick(self, channel: str, session_id: str) -> Channel | None:
        del session_id
        return self.phone if channel == "telegram" else self.screen

    def started(self, session_id: str, channel: str, private: bool = False) -> None:
        at = utc_text(self.clock.now())
        batch = [
            NewEvent(
                SESSION_STARTED,
                READ_VERSION[SESSION_STARTED],
                {"channel": channel, "mode": None},
                at,
            )
        ]
        if private:
            batch.append(NewEvent(RUN_STARTED, 2, {"private": True}, at, run_id="r1"))
        assert run(self.log.append(session_id, batch, 0)) is not None

    def enqueue(self, session_id: str, text: str) -> str:
        out_id = oid(session_id, text)
        out = Outbound(out_id=out_id, session_id=session_id, kind="reply", text=text)
        assert run(self.outbox.enqueue(out)) is None
        return out_id

    def round(self) -> None:
        assert run(self.sender.round()) is None

    def rows(self, session_id: str) -> dict[str, OutboxRow]:
        found = run(self.outbox.rows_of(session_id))
        assert not isinstance(found, Failure)
        return {row.out_id: row for row in found}

    def due(self) -> list[str]:
        found = run(self.outbox.due())
        assert not isinstance(found, Failure)
        return [out.text for out in found]


def run[T](step: Coroutine[object, object, T]) -> T:
    return asyncio.run(step)


async def _nothing() -> AsyncGenerator[Inbound]:
    return
    yield


@pytest.fixture
def world() -> World:
    made = World()
    made.started(TG, "telegram")
    made.started(SCREEN_CHAT, SCREEN_CHANNEL)
    return made


def test_each_sessions_messages_go_to_its_own_channel_oldest_first(
    world: World,
) -> None:
    world.enqueue(TG, "one")
    world.enqueue(SCREEN_CHAT, "two")
    world.enqueue(TG, "three")
    world.round()
    assert world.phone.texts() == ["one", "three"]
    assert world.screen is not None and world.screen.texts() == ["two"]
    assert world.due() == []
    assert {row.state for row in world.rows(TG).values()} == {"sent"}
    assert world.sender.sent_here(oid(TG, "one"))


def test_a_session_whose_channel_has_nothing_attached_waits_in_the_outbox() -> None:
    world = World(screen=None)
    world.started(SCREEN_CHAT, SCREEN_CHANNEL)
    world.enqueue(SCREEN_CHAT, "two")
    world.round()
    assert world.due() == ["two"]
    world.screen = Shown(SCREEN)
    world.round()
    assert world.screen.texts() == ["two"]


def test_a_session_not_started_yet_waits(world: World) -> None:
    world.enqueue("sess-new", "one")
    world.round()
    assert world.due() == ["one"]


def test_a_failed_send_holds_the_rest_of_its_session_and_no_other(world: World) -> None:
    world.phone.answers.append(failed("unavailable"))
    world.enqueue(TG, "one")
    world.enqueue(TG, "two")
    world.enqueue(SCREEN_CHAT, "three")
    world.round()
    assert world.phone.texts() == []
    assert world.screen is not None and world.screen.texts() == ["three"]
    assert world.rows(TG)[oid(TG, "one")].state == "pending"
    assert world.rows(TG)[oid(TG, "two")].state == "pending"
    world.round()
    assert world.phone.texts() == ["one", "two"]


def test_a_message_the_channel_refuses_is_given_up_and_the_next_goes(
    world: World,
) -> None:
    world.phone.answers.append(failed("invalid_input"))
    world.enqueue(TG, "one")
    world.enqueue(TG, "two")
    world.round()
    assert world.phone.texts() == ["two"]
    given = world.rows(TG)[oid(TG, "one")]
    assert (given.state, given.reason) == ("given_up", "Made-up invalid_input answer.")


def test_a_long_refusal_is_cut_to_what_the_outbox_keeps(world: World) -> None:
    long = Failure(kind="invalid_input", effect="none", message="x" * 900, source="t")
    world.phone.answers.append(long)
    world.enqueue(TG, "one")
    world.round()
    assert world.rows(TG)[oid(TG, "one")].reason == "x" * 500


def test_a_throttled_channel_gets_nothing_until_its_wait_has_passed(
    world: World,
) -> None:
    world.phone.answers.append(failed("throttled", retry_after_ms=3_000))
    world.enqueue(TG, "one")
    world.enqueue("sess-other-chat", "two")
    world.started("sess-other-chat", "telegram")
    world.round()
    assert world.phone.texts() == []
    world.clock.seconds += 2.9
    world.round()
    assert world.phone.texts() == []
    world.clock.seconds += 0.2
    world.round()
    assert world.phone.texts() == ["one", "two"]


@pytest.mark.parametrize("kind", ["fatal", "denied"])
def test_a_channel_that_refuses_the_bot_is_stopped_until_the_service_starts_again(
    world: World, kind: FailureKind
) -> None:
    world.phone.answers.append(failed(kind))
    world.enqueue(TG, "one")
    world.enqueue(SCREEN_CHAT, "two")
    world.round()
    world.clock.seconds += 3_600
    world.round()
    assert world.phone.texts() == []
    assert world.screen is not None and world.screen.texts() == ["two"]
    assert world.sender.stopped == {"telegram": f"Made-up {kind} answer."}
    assert world.due() == ["one"]


def test_a_private_sessions_message_never_leaves_the_mac(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    world.started("sess-private", "telegram", private=True)
    world.enqueue("sess-private", "secret one")
    world.enqueue("sess-private", "secret two")
    with caplog.at_level(logging.WARNING):
        world.round()
        # Held again each round, but logged once.
        world.round()
    assert world.phone.texts() == []
    assert world.due() == ["secret one", "secret two"]
    held = [line for line in caplog.messages if HELD_PRIVATE in line]
    assert held == [f"{HELD_PRIVATE} Session sess-pri."]
    assert "secret" not in caplog.text


def test_a_reply_goes_to_the_phone_once_private_is_off(world: World) -> None:
    world.started("sess-private", "telegram", private=True)
    world.enqueue("sess-private", "now shared")
    world.round()
    assert world.phone.texts() == []
    payload: JsonObject = {"session": "sess-private", "to": False, "client": "Made-up"}
    at = utc_text(world.clock.now())
    off = NewEvent(PRIVACY_CHANGED, READ_VERSION[PRIVACY_CHANGED], payload, at)
    assert run(world.log.append(side_log_id("sess-private"), [off], 0)) == 1
    world.round()
    assert world.phone.texts() == ["now shared"]


def test_a_chat_you_set_private_keeps_its_messages_off_the_phone(
    world: World,
) -> None:
    world.started("sess-private", "telegram")
    payload: JsonObject = {"session": "sess-private", "to": True, "client": "Made-up"}
    at = utc_text(world.clock.now())
    on = NewEvent(PRIVACY_CHANGED, READ_VERSION[PRIVACY_CHANGED], payload, at)
    assert run(world.log.append(side_log_id("sess-private"), [on], 0)) == 1
    world.enqueue("sess-private", "secret")
    world.round()
    assert world.phone.texts() == [] and world.due() == ["secret"]


def test_a_private_sessions_message_reaches_a_channel_on_the_mac(world: World) -> None:
    world.started("sess-private", SCREEN_CHANNEL, private=True)
    world.enqueue("sess-private", "mine")
    world.round()
    assert world.screen is not None and world.screen.texts() == ["mine"]


def test_a_store_that_fails_ends_the_round_with_its_failure(world: World) -> None:
    broken = failed("unavailable")

    async def due() -> Failure:
        return broken

    world.outbox.due = due  # type: ignore[method-assign]  # a store that fails
    assert run(world.sender.round()) == broken


# A question shown again.


def question(session_id: str) -> Outbound:
    return Outbound(
        out_id=oid(session_id, "q"), session_id=session_id, kind="notice", text="Ask?"
    )


def test_a_question_not_shown_here_is_shown_once_more_marked_as_a_repeat(
    world: World,
) -> None:
    assert run(world.sender.show_again(question(TG))) is None
    assert run(world.sender.show_again(question(TG))) is None
    (again,) = world.phone.sent
    assert (again.text, again.maybe_duplicate) == ("Ask?", True)


def test_a_question_this_process_sent_is_not_shown_again(world: World) -> None:
    out = question(TG)
    assert run(world.outbox.enqueue(out)) is None
    world.round()
    assert run(world.sender.show_again(out)) is None
    assert [shown.maybe_duplicate for shown in world.phone.sent] == [False]


def test_a_question_not_yet_sent_is_left_to_the_round_and_shown_once(
    world: World,
) -> None:
    out = question(TG)
    assert run(world.outbox.enqueue(out)) is None
    assert run(world.sender.show_again(out)) is None
    assert world.phone.sent == []
    world.round()
    assert [shown.maybe_duplicate for shown in world.phone.sent] == [False]


def test_a_private_sessions_question_is_not_shown_again_off_the_mac(
    world: World,
) -> None:
    world.started("sess-private", "telegram", private=True)
    assert run(world.sender.show_again(question("sess-private"))) is None
    assert world.phone.sent == []


def test_a_question_shown_again_that_fails_is_logged_and_tried_again_later(
    world: World,
) -> None:
    world.phone.answers.append(failed("unavailable"))
    assert run(world.sender.show_again(question(TG))) is None
    assert run(world.sender.show_again(question(TG))) is None
    assert len(world.phone.sent) == 1


# The loop.


def test_a_wake_sends_at_once_and_the_loop_ends_on_a_store_failure(
    world: World,
) -> None:
    world.enqueue(TG, "one")

    async def scenario() -> Failure:
        broken = failed("unavailable")
        calls = 0
        real_due = world.outbox.due

        async def due() -> object:
            nonlocal calls
            calls += 1
            if calls == 1:
                # Woken during the first round: the second follows at once.
                world.sender.wake.wake()
            return broken if calls == 3 else await real_due()

        world.outbox.due = due  # type: ignore[method-assign]  # fails the third round
        ended = await world.sender.run()
        assert ended is not None
        return ended

    assert asyncio.run(scenario()).message == "Made-up unavailable answer."
    assert world.phone.texts() == ["one"]
    assert world.clock.slept == [5.0]


def test_a_stop_lets_the_send_under_way_end_and_begins_no_other(world: World) -> None:
    world.enqueue(TG, "one")
    world.enqueue(TG, "two")
    real_send = world.phone.send

    async def send(out: Outbound) -> DeliveryReceipt | Failure:
        # The stop comes while the first send is under way.
        world.sender.stop()
        return await real_send(out)

    world.phone.send = send  # type: ignore[method-assign]  # stops mid-send
    rounds = 0
    real_due = world.outbox.due

    async def due() -> object:
        # The fake clock never waits, so a loop that went on after the stop
        # would never give the test back: a second round fails it instead.
        nonlocal rounds
        rounds += 1
        assert rounds == 1, "the sender began a round after the stop"
        return await real_due()

    world.outbox.due = due  # type: ignore[method-assign]  # counts the rounds

    async def scenario() -> Failure | None:
        return await world.sender.run()

    assert asyncio.run(scenario()) is None
    world.outbox.due = real_due  # type: ignore[method-assign]  # reads the rows
    assert world.phone.texts() == ["one"]
    assert world.due() == ["two"]


def test_a_stop_while_waiting_ends_the_loop_at_once(world: World) -> None:
    async def scenario() -> Failure | None:
        running = asyncio.ensure_future(world.sender.run())
        await asyncio.sleep(0)
        world.sender.stop()
        # Bounded in real time, so a loop that does not end fails the test.
        return await asyncio.wait_for(running, 5.0)

    assert asyncio.run(scenario()) is None


# The Mac, whose clients' receipts mark what they show.

APP = "sess-app"


def put(world: World, out: Outbound) -> str:
    assert run(world.outbox.enqueue(out)) is None
    return out.out_id


def row_of(world: World, out_id: str) -> OutboxRow:
    found = run(world.outbox.row(out_id))
    assert isinstance(found, OutboxRow), found
    return found


async def a_client_shows(world: World, out_id: str) -> None:
    receipt = DeliveryReceipt(at=utc_text(world.clock.now()), channel="mac")
    assert await world.outbox.mark_sent(out_id, receipt) is None


# A terminal chat's session is shown on the Mac by the owner link too.
@pytest.mark.parametrize("channel", ["mac", "terminal"])
def test_a_reply_on_the_mac_waits_for_a_client_s_receipt(
    world: World, channel: str
) -> None:
    world.started(APP, channel)
    reply = world.enqueue(APP, "one")
    world.round()
    assert row_of(world, reply).state == "pending"
    assert world.phone.sent == []
    assert world.screen is not None and world.screen.sent == []


def test_a_question_on_the_mac_is_marked_sent_at_once_and_not_as_shown_here(
    world: World,
) -> None:
    world.started(APP, "mac")
    asked = put(world, question(APP))
    world.round()
    shown = row_of(world, asked)
    assert (shown.state, shown.sent_at) == ("sent", utc_text(world.clock.now()))
    assert world.phone.sent == []
    assert not world.sender.sent_here(asked)
    # The stream shows it again, so nothing is pushed.
    assert run(world.sender.show_again(question(APP))) is None
    assert world.phone.sent == []


def test_a_row_s_own_place_comes_before_its_session_s(world: World) -> None:
    service = service_session_id()
    to_phone = put(
        world,
        Outbound(
            out_id=oid(service, "phone"),
            session_id=service,
            kind="notice",
            text="Safe mode began.",
            place="phone",
        ),
    )
    to_mac = put(
        world,
        Outbound(
            out_id=oid(service, "mac"),
            session_id=service,
            kind="notice",
            text="Safe mode began.",
            place="mac",
        ),
    )
    in_a_chat = put(
        world,
        Outbound(
            out_id=oid(TG, "mac"), session_id=TG, kind="reply", text="Hi.", place="mac"
        ),
    )
    world.round()
    assert world.phone.texts() == ["Safe mode began."]
    assert row_of(world, to_phone).state == "sent"
    # A notice of the service's session, and a reply, wait for a client.
    assert row_of(world, to_mac).state == "pending"
    assert row_of(world, in_a_chat).state == "pending"


@dataclass
class ShownOnTheMacMeanwhile:
    """A channel during whose send a client's receipt marks the row, then answers."""

    world: World
    answer: Failure | None = None
    sent: list[Outbound] = field(default_factory=lambda: [])
    capabilities: Capabilities = PHONE

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        await a_client_shows(self.world, out.out_id)
        self.sent.append(out)
        return self.answer or DeliveryReceipt(at=utc_text(START))

    def receive(self) -> AsyncGenerator[Inbound]:
        return _nothing()

    async def ack(self, native_id: str) -> None:
        del native_id

    async def show_progress(self, run_id: str, text: str) -> None:
        del run_id, text


@pytest.mark.parametrize(
    "answer", [None, failed("unavailable"), failed("invalid_input")]
)
def test_a_row_a_client_marked_during_a_push_is_shown_and_the_next_goes(
    answer: Failure | None,
) -> None:
    # The session moved to the Mac while its reply was being pushed to the
    # phone, and a client showed it: each of the three calls after the
    # send meets a row that is sent.
    world = World()
    world.started(TG, "telegram")
    meanwhile = ShownOnTheMacMeanwhile(world, answer)
    world.phone = meanwhile  # type: ignore[assignment]
    first = world.enqueue(TG, "one")
    second = world.enqueue(TG, "two")
    world.round()
    assert [out.text for out in meanwhile.sent] == ["one", "two"]
    assert row_of(world, first).state == row_of(world, second).state == "sent"
    # Only a push the phone took counts as shown here.
    assert world.sender.sent_here(first) == (answer is None)


def test_a_channel_s_answer_after_a_clash_still_holds_the_channel() -> None:
    world = World()
    world.started(TG, "telegram")
    world.started("sess-telegram-2", "telegram")
    meanwhile = ShownOnTheMacMeanwhile(world, failed("throttled", 5_000))
    world.phone = meanwhile  # type: ignore[assignment]
    world.enqueue(TG, "one")
    world.enqueue("sess-telegram-2", "two")
    world.round()
    # The phone said to wait, so the other session's row waits too.
    assert [out.text for out in meanwhile.sent] == ["one"]
    assert world.due() == ["two"]


def test_a_message_shown_on_the_mac_and_pushed_too_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    world = World()
    world.started(TG, "telegram")
    world.phone = ShownOnTheMacMeanwhile(world)  # type: ignore[assignment]
    world.enqueue(TG, "one")
    with caplog.at_level(logging.WARNING):
        world.round()
    assert "A message a client showed was also sent to telegram." in caplog.text


def test_a_question_marked_on_the_mac_is_shown_on_the_phone_after_a_move(
    world: World,
) -> None:
    world.started(APP, "mac")
    put(world, question(APP))
    world.round()
    moved = NewEvent(
        "session_moved",
        1,
        {"session": APP, "to": "phone", "was": "mac", "by": "you"},
        utc_text(world.clock.now()),
    )
    assert run(world.log.append(side_log_id(APP), [moved], 0)) == 1
    assert run(world.sender.show_again(question(APP))) is None
    (again,) = world.phone.sent
    assert (again.text, again.maybe_duplicate) == ("Ask?", True)


def test_a_row_a_client_marked_before_its_push_began_is_not_pushed() -> None:
    class ShownFirst(InMemoryOutbox):
        async def start_send(self, out_id: str) -> None | Failure:
            await a_client_shows(world, out_id)
            return await super().start_send(out_id)

    world = World()
    world.outbox = ShownFirst(world.clock, MAX_RECORD_BYTES)
    world.sender = Sender(
        SenderParts(
            outbox=world.outbox,
            log=world.log,
            clock=world.clock,
            channels=ReplyPlaces(world.log, JobSessions(InMemoryJobLedger())),
            pick=world.pick,
        )
    )
    world.started(TG, "telegram")
    world.enqueue(TG, "one")
    world.enqueue(TG, "two")
    world.round()
    assert world.phone.sent == []
    assert world.due() == []


def test_a_clash_on_a_row_no_client_marked_still_ends_the_round(world: World) -> None:
    class Clashing(InMemoryOutbox):
        async def start_send(self, out_id: str) -> None | Failure:
            return failed("conflict")

    world.outbox = Clashing(world.clock, MAX_RECORD_BYTES)
    world.sender = Sender(
        SenderParts(
            outbox=world.outbox,
            log=world.log,
            clock=world.clock,
            channels=ReplyPlaces(world.log, JobSessions(InMemoryJobLedger())),
            pick=world.pick,
        )
    )
    world.enqueue(TG, "one")
    assert run(world.sender.round()) == failed("conflict")


def test_a_private_session_s_row_that_names_the_phone_still_never_leaves_the_mac(
    world: World,
) -> None:
    world.started(APP, "mac", private=True)
    out = put(
        world,
        Outbound(
            out_id=oid(APP, "x"),
            session_id=APP,
            kind="reply",
            text="Hi.",
            place="phone",
        ),
    )
    world.round()
    assert world.phone.sent == []
    assert row_of(world, out).state == "pending"


def test_the_rows_of_a_session_the_sender_does_not_take_wait(world: World) -> None:
    def takes(session_id: str) -> bool:
        return session_id == "sess-other"

    world.sender = Sender(dataclasses.replace(world.parts, takes_session=takes))
    world.started("sess-other", "telegram")
    waiting = world.enqueue(TG, "Held.")
    went = world.enqueue("sess-other", "Sent.")
    world.round()
    assert world.phone.texts() == ["Sent."]
    assert world.rows(TG)[waiting].state == "pending"
    assert world.rows("sess-other")[went].state == "sent"
