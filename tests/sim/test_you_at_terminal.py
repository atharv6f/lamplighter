"""You at the terminal on the link: acts sent until answered, replies seen once."""

import asyncio
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Literal

import pytest

from lamplighter.core import MAC_CHANNEL
from lamplighter.ports import JsonObject, owner_wire, session_id_for
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import (
    OwnerLink,
    Refusal,
    StreamMessage,
    Watch,
    connection_ended,
    refusal,
)
from lamplighter.ports.owner_records import LinkHelloParams, LinkHelloReturns
from tests.owner_link.fake import FakeService
from tests.owner_link.samples import sample_record
from tests.sim.clock import START, SimClock
from tests.sim.loop import LoopTime, VirtualLoop
from tests.sim.you_at_terminal import Typed, YouAtTerminal, use_terminal
from tests.test_owner_socket import HeldStream

SESSION = "made-up-session"


@dataclass
class Service:
    """What each connection of a made-up service answers, kept across connections.

    `cut` names the acts whose answer the connection's end cuts off, once
    each. `refused` gives, for an act, the refusal it is answered with,
    once. `streams` holds, for each connection in turn, what its watch
    sends before the service ends it. `safe` puts the service in safe mode.
    """

    cut: list[str] = field(default_factory=list[str])
    refused: dict[str, Refusal] = field(default_factory=dict[str, Refusal])
    streams: list[list[StreamMessage | None]] = field(
        default_factory=list[list[StreamMessage | None]]
    )
    questions: tuple[records.Question, ...] = ()
    safe: bool = False
    acts: list[tuple[str, JsonObject]] = field(
        default_factory=list[tuple[str, JsonObject]]
    )
    watched_from: list[int | None] = field(default_factory=list[int | None])

    connections: list["_Connection"] = field(default_factory=list["_Connection"])

    def connect(self) -> OwnerLink:
        """Give a new connection, whose watch sends this connection's messages."""
        made = _Connection(self, self.streams.pop(0) if self.streams else [])
        self.connections.append(made)
        return made

    async def end(self) -> None:
        """End every connection, as the service's end does."""
        for connection in self.connections:
            await connection.end()


class _Connection:
    # One connection: its stream sends its messages, and ends with the
    # service, or once an act's answer is cut off.

    def __init__(self, service: Service, messages: list[StreamMessage | None]) -> None:
        self._service = service
        self._stream = HeldStream()
        for message in messages:
            self._stream.messages.put_nowait(message)
        self._ended = False

    async def hello(self, params: LinkHelloParams) -> LinkHelloReturns | Refusal:
        return FakeService().hello()

    async def read(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        assert call == "session.get", call
        session = _session(str(params["session"]), "mac")
        return owner_wire.to_wire(records.SessionGetReturns(session=session, at_pos=1))

    async def act(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        service = self._service
        if self._ended:
            return connection_ended()
        service.acts.append((call, params))
        if call in service.cut:
            service.cut.remove(call)
            await self.end()
            return connection_ended()
        return service.refused.pop(call, {})

    async def end(self) -> None:
        if not self._ended:
            self._ended = True
            await self._stream.close()

    async def watch(self, after_pos: int | None) -> Watch | Refusal:
        if self._ended:
            return connection_ended()
        service = self._service
        service.watched_from.append(after_pos)
        safe = sample_record(records.SafeModeFacts) if service.safe else None
        status = sample_record(records.Status, safe_mode=safe)
        snapshot = sample_record(
            records.WatchOpenReturns,
            start_over=False,
            status=status,
            questions=service.questions,
        )
        return Watch(snapshot=snapshot, stream=self._stream)


def _session(session_id: str, place: records.Place) -> records.Session:
    return sample_record(
        records.Session, id=session_id, reply_place=place, run=None, state="idle"
    )


def _reply(out_id: str) -> records.ReplyItem:
    return sample_record(records.ReplyItem, out_id=out_id, held=False)


def _changes(pos: int, *changes: records.Change) -> records.WatchChangesParams:
    return sample_record(records.WatchChangesParams, pos=pos, changes=changes)


def _question(asked_on: records.Place = "mac") -> records.Question:
    return sample_record(
        records.Question,
        id="made-up-question",
        session=SESSION,
        level="strong",
        code="1234",
        asked_on=asked_on,
        ending=None,
    )


def _played(service: Service, you: YouAtTerminal, *seconds: float) -> None:
    # One process of the service for each of `seconds`, each lasting that
    # long on the clock: you start to use the terminal as it starts, and
    # your connection ends as it ends.
    time = LoopTime()
    clock = SimClock(time)

    async def whole() -> None:
        for lasting in seconds:
            using = asyncio.ensure_future(use_terminal(service.connect, clock, you))
            await asyncio.sleep(lasting)
            await service.end()
            await using

    asyncio.run(whole(), loop_factory=lambda: VirtualLoop(time))


def _you() -> YouAtTerminal:
    return YouAtTerminal([], lambda session, reply: None, lambda question: [])


def test_your_first_line_starts_your_session_and_the_next_is_sent_to_it() -> None:
    service = Service()
    you = _you()
    you.add([you.line(START, None, "A made-up line."), you.line(START, None, "More.")])
    _played(service, you, 1)
    calls = [(call, params["request_id"]) for call, params in service.acts]
    assert calls == [("session.start", "line-1"), ("session.send", "line-2")]
    started = session_id_for(MAC_CHANNEL, "line-1")
    assert you.session_id == started
    assert service.acts[1][1]["session"] == started
    assert you.to_type == []


def test_a_line_cut_off_is_sent_again_at_the_next_start_with_its_id() -> None:
    service = Service(cut=["session.start"])
    you = _you()
    line = you.line(START, None, "A made-up line.")
    you.add([line])
    _played(service, you, 1, 1)
    # A start both times: the one cut off may have made no session to send to.
    assert [(call, params["request_id"]) for call, params in service.acts] == [
        ("session.start", "line-1"),
        ("session.start", "line-1"),
    ]
    assert you.session_id == session_id_for(MAC_CHANNEL, "line-1")
    assert you.to_type == []
    assert you.typed == [line]


def _refusal(effect: Literal["none", "done"]) -> Refusal:
    return sample_record(
        records.ErrorData, kind="denied", effect=effect, reason="cap_reached"
    )


def test_a_line_refused_once_saved_is_typed_and_the_next_is_sent() -> None:
    # As at the day's cap: the line is saved and its run ends at once.
    service = Service(refused={"session.send": _refusal("done")})
    you = _you()
    lines = [you.line(START, None, f"Line {n}.") for n in (1, 2, 3)]
    you.add(lines)
    _played(service, you, 1)
    assert [params["request_id"] for _, params in service.acts] == [
        "line-1",
        "line-2",
        "line-3",
    ]
    assert you.to_type == []
    assert you.typed == lines


def test_a_line_refused_with_nothing_saved_is_a_fault() -> None:
    service = Service(refused={"session.send": _refusal("none")})
    you = _you()
    you.add([you.line(START, None, "Line 1."), you.line(START, None, "Line 2.")])
    with pytest.raises(AssertionError, match="the service refused"):
        _played(service, you, 1)


def test_a_line_waits_for_its_time() -> None:
    service = Service()
    you = _you()
    you.add([you.line(START + timedelta(seconds=60), None, "Later.")])
    _played(service, you, 30, 31)
    assert [call for call, _ in service.acts] == ["session.start"]
    (_, params) = service.acts[0]
    assert params["text"] == "Later."


def test_a_reply_on_the_mac_is_drawn_once_with_its_receipt() -> None:
    seen: list[tuple[str, str | None]] = []
    first = _changes(
        3,
        records.SessionChange(session=_session(SESSION, "mac")),
        records.ItemChange(session=SESSION, item=_reply("out-1")),
    )
    # The next start's watch sends it again, from an older place.
    service = Service(streams=[[first], [first]])
    you = YouAtTerminal(
        [], lambda session, reply: seen.append((session, reply.out_id)), lambda q: []
    )
    _played(service, you, 1, 1)
    assert seen == [(SESSION, "out-1")]
    assert service.acts == [
        ("delivery.shown", {"out_id": "out-1", "request_id": "shown-out-1"})
    ]
    assert you.after_pos == 3
    assert service.watched_from == [0, 3]


def test_a_reply_on_the_phone_is_not_yours_to_draw() -> None:
    seen: list[str] = []
    phone = _changes(
        2,
        records.SessionChange(session=_session(SESSION, "phone")),
        records.ItemChange(session=SESSION, item=_reply("out-1")),
    )
    service = Service(streams=[[phone]])
    you = YouAtTerminal([], lambda session, reply: seen.append(session), lambda q: [])
    _played(service, you, 1)
    assert seen == []
    assert service.acts == []


def test_a_reply_in_a_session_not_seen_yet_reads_its_place() -> None:
    seen: list[str] = []
    service = Service(
        streams=[[_changes(2, records.ItemChange(session=SESSION, item=_reply("o")))]]
    )
    you = YouAtTerminal([], lambda session, reply: seen.append(session), lambda q: [])
    _played(service, you, 1)
    assert seen == [SESSION]


def test_a_receipt_cut_off_is_sent_again_at_the_next_start() -> None:
    reply = _changes(
        2,
        records.SessionChange(session=_session(SESSION, "mac")),
        records.ItemChange(session=SESSION, item=_reply("out-1")),
    )
    service = Service(cut=["delivery.shown"], streams=[[reply]])
    you = _you()
    _played(service, you, 1, 1)
    assert [call for call, _ in service.acts] == ["delivery.shown"] * 2
    assert you.owed == []
    # The place is kept back until the change was applied whole.
    assert service.watched_from == [0, 0]


def test_a_receipt_for_a_reply_with_no_row_yet_is_sent_again_at_the_next_change() -> (
    None
):
    seen: list[str | None] = []
    reply = _changes(
        2,
        records.SessionChange(session=_session(SESSION, "mac")),
        records.ItemChange(session=SESSION, item=_reply("out-1")),
    )
    ended = _changes(3, records.SessionChange(session=_session(SESSION, "mac")))
    service = Service(
        refused={"delivery.shown": refusal("no_such", "Made up.")},
        streams=[[reply, ended]],
    )
    you = YouAtTerminal(
        [], lambda session, reply: seen.append(reply.out_id), lambda q: []
    )
    _played(service, you, 1)
    # A new request, since the service answers the first the same each time.
    ids = [params["request_id"] for _, params in service.acts]
    assert ids == ["shown-out-1", "shown-out-1-1"]
    assert seen == ["out-1"]
    assert you.owed == []


def test_a_question_on_the_mac_is_handed_over_once_with_its_code() -> None:
    asked: list[str] = []
    question = _question()
    again = _changes(2, records.ItemChange(session=SESSION, item=question))
    service = Service(questions=(question,), streams=[[again]])

    def answer(asking: records.Question) -> list[Typed]:
        asked.append(asking.id)
        return [you.answer(START, asking, "yes")]

    you = YouAtTerminal([], lambda session, reply: None, answer)
    _played(service, you, 1)
    assert asked == [question.id]
    (call, params) = service.acts[0]
    assert call == "question.answer"
    assert params["answer"] == "yes"
    assert params["proof"] == {"kind": "code", "code": "1234"}


def test_a_watch_that_ends_before_the_service_is_opened_again_from_its_place() -> None:
    asked: list[str] = []
    later = _changes(3, records.ItemChange(session=SESSION, item=_question()))
    # The stream's end, then what the next watch sends.
    service = Service(streams=[[_changes(2), None, later]])
    you = YouAtTerminal([], lambda s, r: None, lambda q: asked.append(q.id) or [])
    _played(service, you, 1)
    assert service.watched_from == [0, 2]
    assert asked == ["made-up-question"]


def test_a_question_on_the_phone_is_not_handed_over() -> None:
    asked: list[str] = []
    service = Service(questions=(_question("phone"),))
    you = YouAtTerminal([], lambda s, r: None, lambda q: asked.append(q.id) or [])
    _played(service, you, 1)
    assert asked == []


def test_in_safe_mode_you_type_nothing() -> None:
    service = Service(safe=True)
    you = _you()
    you.add([you.line(START, None, "A made-up line.")])
    _played(service, you, 1)
    assert service.acts == []
    assert len(you.to_type) == 1
