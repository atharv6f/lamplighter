"""A client's receipt for a message it showed on the Mac, through the act runner.

The stores are the real SQLite ones on one file, as the service has them,
so the receipt is saved in one transaction with its request.
"""

import asyncio
import dataclasses
import sqlite3
from collections.abc import AsyncGenerator, Callable, Coroutine
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryInbox, InMemoryJobLedger
from lamplighter.adapters.sqlite import SqliteActStore, SqliteEventLog, SqliteOutbox
from lamplighter.app.link import ACTS, ActRunner, LinkContext, RunnerParts, SignalHub
from lamplighter.core import (
    JobSessions,
    ReplyPlaces,
    Sender,
    deleted_notice,
    results_waiting,
)
from lamplighter.core.event_types import READ_VERSION, SESSION_MOVED, SESSION_STARTED
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.core.sender import SenderParts
from lamplighter.ports import (
    Capabilities,
    DeliveryReceipt,
    Failure,
    FailureKind,
    Inbound,
    NewEvent,
    Outbound,
    OutboxRow,
    out_id_for,
    service_session_id,
    side_log_id,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import DeliveryShownParams, Place, Status
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.settings_kit import settings_parts
from tests.sqlite.helpers import opened

LIMIT = 200_000
PHONE = "sess-phone"
APP = "sess-app"
PHONE_SAYS = Capabilities(buttons=True, edits=True, leaves_mac=True)


class CountingHub(SignalHub):
    """A hub that counts how often the status was said to change."""

    def __init__(self) -> None:
        """Start with no change told."""
        super().__init__()
        self.status_told = 0

    def status_changed(self) -> None:
        """Count the change, then mark it as the hub does."""
        self.status_told += 1
        super().status_changed()


async def _no_status() -> Status | Failure:
    raise AssertionError("a receipt reads no status")


@dataclass
class Bench:
    """The stores, the places, the runner with the link's own acts, and the clock."""

    connection: sqlite3.Connection
    clock: FakeClock
    log: SqliteEventLog
    outbox: SqliteOutbox
    places: ReplyPlaces
    hub: CountingHub
    runner: ActRunner
    acts: SqliteActStore
    asked: list[int] = field(default_factory=lambda: [0])

    def started(self, session_id: str, channel: str) -> None:
        at = utc_text(self.clock.now())
        payload = {"channel": channel, "mode": None}
        event = NewEvent(SESSION_STARTED, READ_VERSION[SESSION_STARTED], payload, at)
        assert run(self.log.append(session_id, [event], 0)) is not None

    async def moved(self, session_id: str, to: Place) -> None:
        was = "phone" if to == "mac" else "mac"
        payload = {"session": session_id, "to": to, "was": was, "by": "you"}
        event = NewEvent(SESSION_MOVED, 1, payload, utc_text(self.clock.now()))
        stream = side_log_id(session_id)
        before = await self.log.read(stream, 0)
        assert not isinstance(before, Failure), before
        assert await self.log.append(stream, [event], len(before)) is not None

    def put(self, out: Outbound) -> Outbound:
        assert run(self.outbox.enqueue(out)) is None
        return out

    def row(self, out: Outbound) -> OutboxRow:
        found = run(self.outbox.row(out.out_id))
        assert isinstance(found, OutboxRow), found
        return found

    async def shown(
        self, out_id: str, request_id: str | None = None
    ) -> JsonObject | Refusal | Failure:
        if request_id is None:
            self.asked[0] += 1
            request_id = f"req-{self.asked[0]}"
        params = DeliveryShownParams(out_id=out_id, request_id=request_id)
        return await self.runner.run("delivery.shown", params, "test")


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def reply(session_id: str, seq: int = 1, **more: Any) -> Outbound:
    out_id = out_id_for(session_id, seq)
    made = Outbound(out_id=out_id, session_id=session_id, kind="reply", text="Done.")
    return dataclasses.replace(made, **more)


class MarkedMeanwhile(SqliteOutbox):
    """An outbox whose row is marked sent by the sender just after a read of it."""

    def __init__(
        self, connection: sqlite3.Connection, clock: FakeClock, max_record_bytes: int
    ) -> None:
        """Keep the clock the sender's receipt is timed by."""
        super().__init__(connection, clock, max_record_bytes)
        self.receipt_clock = clock

    async def row(self, out_id: str) -> OutboxRow | None | Failure:
        """Give the row as it was, then mark it sent as the sender would."""
        found = await super().row(out_id)
        at = utc_text(self.receipt_clock.now())
        receipt = DeliveryReceipt(at=at, channel="mac")
        assert await super().mark_sent(out_id, receipt) is None
        return found


def made_bench(path: Path, outbox_type: type[SqliteOutbox] = SqliteOutbox) -> Bench:
    """Give a bench on a fresh file, whose link reads `outbox_type`'s rows."""
    connection = opened(path)
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    outbox = SqliteOutbox(connection, clock, LIMIT)
    read = outbox_type(connection, clock, LIMIT)
    places = ReplyPlaces(log, JobSessions(InMemoryJobLedger()))
    hub = CountingHub()
    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(LIMIT),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        outbox=read,
        places=places,
        clock=clock,
        settings=settings_parts(),
        operations=no_long_work(hub),
    )
    acts = SqliteActStore(connection, clock, LIMIT)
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
    return Bench(connection, clock, log, outbox, places, hub, runner, acts)


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return made_bench(tmp_path / "state.db")


# A chat the terminal began before it was a client of the link is on the
# Mac too: the terminal now shows its replies through the link.
@pytest.mark.parametrize("channel", ["mac", "terminal"])
def test_a_reply_on_the_mac_is_marked_sent_by_its_first_receipt(
    bench: Bench, channel: str
) -> None:
    bench.started(APP, channel)
    out = bench.put(reply(APP))
    shown_at = utc_text(bench.clock.now())
    answer = run(bench.shown(out.out_id))
    assert isinstance(answer, dict) and isinstance(answer["at_pos"], int)
    row = bench.row(out)
    assert (row.state, row.sent_at) == ("sent", shown_at)
    receipt = bench.connection.execute(
        "SELECT receipt FROM outbox WHERE out_id = ?", (out.out_id,)
    ).fetchone()[0]
    assert '"channel":"mac"' in receipt and shown_at in receipt
    assert bench.hub.status_told == 1


def test_two_clients_receipts_save_one_and_both_get_a_result(bench: Bench) -> None:
    bench.started(APP, "mac")
    out = bench.put(reply(APP))
    first = run(bench.shown(out.out_id))
    sent = bench.row(out)
    run(bench.clock.sleep(3))
    second = run(bench.shown(out.out_id))
    assert isinstance(first, dict) and isinstance(second, dict)
    assert bench.row(out) == sent
    # Both requests are remembered, so each client's repeat is answered.
    again = run(bench.shown(out.out_id, request_id="req-2"))
    assert isinstance(again, dict)
    assert run(bench.acts.find("req-1")) is not None
    assert run(bench.acts.find("req-2")) is not None


@pytest.mark.parametrize("on_the_phone", ["by its session", "by its own place"])
def test_a_receipt_for_a_row_on_the_phone_changes_nothing(
    bench: Bench, on_the_phone: str
) -> None:
    if on_the_phone == "by its session":
        bench.started(PHONE, "telegram")
        out = bench.put(reply(PHONE))
    else:
        bench.started(APP, "mac")
        out = bench.put(reply(APP, kind="notice", place="phone"))
    answer = run(bench.shown(out.out_id))
    assert isinstance(answer, dict)
    assert bench.row(out).state == "pending"


def test_a_receipt_for_a_row_of_a_session_not_started_changes_nothing(
    bench: Bench,
) -> None:
    # A session not started has no place yet.
    out = bench.put(reply(APP))
    assert isinstance(run(bench.shown(out.out_id)), dict)
    assert bench.row(out).state == "pending"
    assert run(results_waiting(bench.outbox, bench.places)) == 0


def test_a_receipt_follows_the_session_s_newest_move(bench: Bench) -> None:
    bench.started(PHONE, "telegram")
    out = bench.put(reply(PHONE))
    run(bench.moved(PHONE, "mac"))
    assert isinstance(run(bench.shown(out.out_id)), dict)
    assert bench.row(out).state == "sent"


def test_a_notice_on_the_mac_is_marked_sent(bench: Bench) -> None:
    out = bench.put(
        Outbound(
            out_id=out_id_for(service_session_id(), 1),
            session_id=service_session_id(),
            kind="notice",
            text="A job finished.",
            place="mac",
        )
    )
    assert isinstance(run(bench.shown(out.out_id)), dict)
    assert bench.row(out).state == "sent"


def test_the_notice_of_a_deleted_session_is_marked_sent(bench: Bench) -> None:
    out = bench.put(deleted_notice("sess-gone", "/made/up/export"))
    assert isinstance(run(bench.shown(out.out_id)), dict)
    assert bench.row(out).state == "sent"


def test_a_row_given_up_stays_given_up(bench: Bench) -> None:
    bench.started(APP, "mac")
    out = bench.put(reply(APP))
    assert run(bench.outbox.start_send(out.out_id)) is None
    assert run(bench.outbox.give_up(out.out_id, "Refused.")) is None
    assert isinstance(run(bench.shown(out.out_id)), dict)
    assert bench.row(out).state == "given_up"


def test_a_row_being_sent_when_its_session_moved_to_the_mac_is_marked(
    bench: Bench,
) -> None:
    bench.started(PHONE, "telegram")
    out = bench.put(reply(PHONE))
    assert run(bench.outbox.start_send(out.out_id)) is None
    run(bench.moved(PHONE, "mac"))
    assert isinstance(run(bench.shown(out.out_id)), dict)
    assert bench.row(out).state == "sent"


def test_a_receipt_for_no_message_is_refused_and_not_remembered(
    bench: Bench,
) -> None:
    missing = out_id_for(APP, 9)
    refused = run(bench.shown(missing, request_id="req-1"))
    assert isinstance(refused, Refusal) and refused.reason == "no_such"
    bench.started(APP, "mac")
    bench.put(reply(APP, 9))
    # The refusal saved nothing, so the same request may come again.
    assert isinstance(run(bench.shown(missing, request_id="req-1")), dict)
    assert bench.hub.status_told == 1


def test_a_row_the_sender_marks_after_the_read_is_not_a_fault(
    tmp_path: Path,
) -> None:
    bench = made_bench(tmp_path / "state.db", MarkedMeanwhile)
    bench.started(APP, "mac")
    out = bench.put(reply(APP))
    answer = run(bench.shown(out.out_id))
    assert isinstance(answer, dict), answer
    assert bench.row(out).state == "sent"


def test_only_replies_waiting_on_the_mac_are_counted(bench: Bench) -> None:
    bench.started(APP, "mac")
    bench.started(PHONE, "telegram")
    first = bench.put(reply(APP, 1))
    bench.put(reply(APP, 2))
    bench.put(reply(PHONE, 1))
    bench.put(reply(APP, 3, kind="notice", place="mac"))
    bench.put(reply(PHONE, 2, place="mac"))
    assert run(results_waiting(bench.outbox, bench.places)) == 3
    run(bench.shown(first.out_id))
    assert run(results_waiting(bench.outbox, bench.places)) == 2
    run(bench.moved(PHONE, "mac"))
    assert run(results_waiting(bench.outbox, bench.places)) == 3


def test_a_reply_being_sent_when_its_session_moved_to_the_mac_is_counted(
    bench: Bench,
) -> None:
    bench.started(PHONE, "telegram")
    out = bench.put(reply(PHONE))
    assert run(bench.outbox.start_send(out.out_id)) is None
    assert run(results_waiting(bench.outbox, bench.places)) == 0
    run(bench.moved(PHONE, "mac"))
    assert run(results_waiting(bench.outbox, bench.places)) == 1


# --- a receipt while the sender pushes the same row


@dataclass
class Phone:
    """The phone's channel: it takes each push, or answers with a failure."""

    answer: Failure | None = None
    sent: list[Outbound] = field(default_factory=lambda: [])
    capabilities: Capabilities = PHONE_SAYS

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        self.sent.append(out)
        return self.answer or DeliveryReceipt(at="2026-11-26T07:35:13.000Z")

    def receive(self) -> AsyncGenerator[Inbound]:
        return _nothing()

    async def ack(self, native_id: str) -> None:
        del native_id

    async def show_progress(self, run_id: str, text: str) -> None:
        del run_id, text


async def _nothing() -> AsyncGenerator[Inbound]:
    for item in ():
        yield item


def _failed(kind: FailureKind) -> Failure:
    return Failure(kind=kind, effect="none", message="Made up.", source="test")


def _shown_before(
    bench: Bench, call: str
) -> Callable[[str], Coroutine[Any, Any, None]]:
    # The owner moves the session to the Mac and a client shows its reply,
    # both just before the sender's call named `call`.
    async def show(out_id: str) -> None:
        await bench.moved(PHONE, "mac")
        answer = await bench.shown(out_id)
        assert isinstance(answer, dict), (call, answer)

    return show


@pytest.mark.parametrize(
    ("call", "answer"),
    [
        ("start_send", None),
        ("mark_sent", None),
        ("mark_failed", _failed("unavailable")),
        ("give_up", _failed("invalid_input")),
    ],
)
def test_a_receipt_before_each_of_the_sender_s_calls_leaves_it_running(
    bench: Bench, call: str, answer: Failure | None
) -> None:
    show = _shown_before(bench, call)

    class ShownBefore(SqliteOutbox):
        async def start_send(self, out_id: str) -> None | Failure:
            if call == "start_send":
                await show(out_id)
            return await super().start_send(out_id)

        async def mark_sent(
            self, out_id: str, receipt: DeliveryReceipt
        ) -> None | Failure:
            if call == "mark_sent":
                await show(out_id)
            return await super().mark_sent(out_id, receipt)

        async def mark_failed(self, out_id: str, failure: Failure) -> None | Failure:
            if call == "mark_failed":
                await show(out_id)
            return await super().mark_failed(out_id, failure)

        async def give_up(self, out_id: str, reason: str) -> None | Failure:
            if call == "give_up":
                await show(out_id)
            return await super().give_up(out_id, reason)

    bench.started(PHONE, "telegram")
    out = bench.put(reply(PHONE))
    later = bench.put(reply(PHONE, 2))
    phone = Phone(answer)

    def pick(channel: str, session_id: str) -> Phone | None:
        del session_id
        return phone if channel == "telegram" else None

    outbox = ShownBefore(bench.connection, bench.clock, LIMIT)
    sender = Sender(SenderParts(outbox, bench.log, bench.clock, bench.places, pick))
    # The round meets a row a client marked, and goes on without a fault.
    assert run(sender.round()) is None
    assert bench.row(out).state == "sent"
    receipt = bench.connection.execute(
        "SELECT receipt FROM outbox WHERE out_id = ?", (out.out_id,)
    ).fetchone()[0]
    assert '"channel":"mac"' in receipt
    # The next reply is now on the Mac too, and waits for a client.
    assert bench.row(later).state == "pending"
    assert run(sender.round()) is None
