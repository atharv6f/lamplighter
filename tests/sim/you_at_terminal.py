"""You at the terminal through a stretch, on the owner link: you type and answer.

The terminal is a client of the service's owner link, as `lamplighter
chat` is. At each start of the service you connect, say hello, and open
your watch from the place you had reached, so the service sends every
change since then. You keep that place, the replies you have drawn and
the receipts still owed across the service's kills, as the terminal keeps
them on its screen.

Each reply with an out id in a session on the Mac you draw once, say so
with `delivery.shown`, and hand to `shown` once the service has taken that.
A reply is saved a moment before its outbox row, so after a kill between
the two you draw it before it has one, and the service knows no such
message. You say so again after the next change, as the Mac app does later.

Each question asked on the Mac is handed to `asked` once, which gives
what you do for it: at once, later, or nothing. Each line of yours you
type at its time: the first in your own session starts it with
`session.start`, and each later one is sent with `session.send`. An act
whose answer the service's end cut off you send again at the next start
with the same request id, which the service answers as it did the first
time, so a line is never typed twice. A line refused once saved, as at
the day's cap, is typed: the chat shows the refusal and goes on.

A watch may end while the connection goes on, as one that a flood of changes has
overrun does. Then you open the next from the place you had reached, as the app does.

A service in safe mode you leave alone until it is started out of it, as
its notice asks: you type nothing there, and the safe mode's own notice
is seen as the Mac app shows it.
"""

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Literal

from lamplighter.core import MAC_CHANNEL
from lamplighter.ports import Clock, owner_wire, session_id_for
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import (
    NewConnection,
    OwnerLink,
    Refusal,
    StreamMessage,
    connection_ended,
)
from lamplighter.ports.owner_records import (
    ClientInfo,
    CodeProof,
    ItemChange,
    LinkHelloParams,
    Question,
    QuestionAnswerParams,
    ReplyItem,
    Session,
    SessionChange,
    SessionGetParams,
    SessionGetReturns,
    SessionSendParams,
    SessionStartParams,
    SessionStopParams,
    WatchCaughtUpParams,
    WatchChangesParams,
    WatchOpenReturns,
)

# How long you wait before trying again when the service does not take
# your connection.
OPEN_EVERY_S = 600.0

type _NextMessage = Callable[[], Coroutine[Any, Any, StreamMessage | None]]


@dataclass(frozen=True, slots=True)
class Line:
    """A line you type, with the request id that sends it."""

    text: str
    request_id: str


@dataclass(frozen=True, slots=True)
class Stop:
    """Ctrl-C: the session's open run stopped, if one is open."""

    request_id: str


@dataclass(frozen=True, slots=True)
class Answer:
    """Your answer to one question. A yes to a strong one takes its code."""

    question: Question
    answer: Literal["yes", "no"]
    request_id: str


type Act = Line | Stop | Answer


@dataclass(frozen=True, slots=True)
class Typed:
    """One thing you do at the terminal: from when, in which session, and what.

    `session` is None for your own session.
    """

    at: datetime
    session: str | None
    act: Act


@dataclass(frozen=True, slots=True)
class Receipt:
    """Your word that you drew `reply`, in `session`, not taken yet."""

    session: str
    reply: ReplyItem
    request_id: str


@dataclass
class YouAtTerminal:
    """You at the terminal through every process of a stretch.

    `to_type` holds what you have yet to do, or to do again, oldest first.
    `shown` is told of each reply you drew and the session it came in, once
    the service has taken its receipt.
    `asked` is given each question asked on the Mac, and gives what you
    do for it. `session_id` is your own session, once you have started it.
    `after_pos` is the newest place your watch applied, `drawn` each
    reply's out id you drew, and `owed` each receipt the service has not
    taken yet. `places` is each session's reply place, as its newest
    change said.
    """

    to_type: list[Typed]
    shown: Callable[[str, ReplyItem], None]
    asked: Callable[[Question], list[Typed]]
    session_id: str | None = None
    after_pos: int = 0
    drawn: set[str] = field(default_factory=set[str])
    owed: list[Receipt] = field(default_factory=list[Receipt])
    asks_seen: set[str] = field(default_factory=set[str])
    sessions: dict[str, Session] = field(default_factory=dict[str, Session])
    acts: int = 0
    typed: list[Typed] = field(default_factory=list[Typed])

    def line(self, at: datetime, session: str | None, text: str) -> Typed:
        """Give a new line of yours, with a request id of its own."""
        return Typed(at, session, Line(text, self.request_id("line")))

    def stop(self, at: datetime, session: str | None) -> Typed:
        """Give a new Ctrl-C of yours, with a request id of its own."""
        return Typed(at, session, Stop(self.request_id("stop")))

    def answer(
        self, at: datetime, question: Question, answer: Literal["yes", "no"]
    ) -> Typed:
        """Give your answer to `question`, with a request id of its own."""
        made = Answer(question, answer, self.request_id("answer"))
        return Typed(at, question.session, made)

    def add(self, typed: list[Typed]) -> None:
        """Keep more to do, in the order of their times."""
        self.to_type = sorted([*self.to_type, *typed], key=lambda each: each.at)

    def request_id(self, kind: str) -> str:
        """Give a request id no other act of yours has."""
        self.acts += 1
        return f"{kind}-{self.acts}"


async def use_terminal(
    connect: NewConnection, clock: Clock, you: YouAtTerminal
) -> None:
    """Use the terminal until the process ends, trying again while it is not taken."""
    while not await _used(connect(), clock, you):
        await clock.sleep(OPEN_EVERY_S)


async def _used(link: OwnerLink, clock: Clock, you: YouAtTerminal) -> bool:
    # True once the connection was used until the process's end, or left
    # alone in safe mode; False when the service did not take it.
    hello = await link.hello(
        LinkHelloParams(protocols=(1,), client=ClientInfo(name="terminal", version="1"))
    )
    if isinstance(hello, Refusal):
        return False
    used = False
    # A connection that has ended refuses the next watch.
    while not isinstance(watch := await link.watch(you.after_pos), Refusal):
        used = True
        snapshot = watch.snapshot
        assert isinstance(snapshot, WatchOpenReturns)
        assert not snapshot.start_over, "the service lost the place you had reached"
        if snapshot.status.safe_mode is not None:
            break
        for question in snapshot.questions:
            _seen_asked(you, question)
        if await _receipts_owed(link, you):
            await _talk(link, watch.stream.next, clock, you)
    return used


async def _talk(
    link: OwnerLink, next_message: _NextMessage, clock: Clock, you: YouAtTerminal
) -> None:
    # Do each thing as it falls due, and apply each message of the stream
    # as it comes, until the stream or the connection ends. The read of the
    # next message is kept while a thing of yours is done, so none is lost.
    reading = asyncio.ensure_future(next_message())
    try:
        while True:
            due = _due(you, clock.now())
            if due is not None:
                if not await _done(link, you, due):
                    return
                continue
            if not await _waited(reading, clock, you):
                continue
            message = reading.result()
            if message is None:
                return
            if not await _applied(link, you, message):
                return
            reading = asyncio.ensure_future(next_message())
    finally:
        reading.cancel()


async def _waited(
    reading: asyncio.Future[StreamMessage | None], clock: Clock, you: YouAtTerminal
) -> bool:
    # Wait for the stream's next message, or the time the next thing of
    # yours falls due, whichever comes first. True when the message came.
    later = [(each.at - clock.now()).total_seconds() for each in you.to_type]
    if not later:
        await asyncio.wait({reading})
        return True
    timer = asyncio.ensure_future(clock.sleep(max(0.0, min(later))))
    try:
        await asyncio.wait({reading, timer}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        timer.cancel()
    return reading.done()


def _due(you: YouAtTerminal, now: datetime) -> Typed | None:
    return next((each for each in you.to_type if each.at <= now), None)


async def _done(link: OwnerLink, you: YouAtTerminal, typed: Typed) -> bool:
    # Do one thing. False once the connection has ended, with it left to
    # do again at the next start.
    act = typed.act
    if isinstance(act, Line):
        found = await _typed_line(link, you, typed.session, act)
    elif isinstance(act, Stop):
        found = await _stopped(link, you, typed.session, act)
    else:
        found = await _answered(link, act)
    if found == connection_ended():
        return False
    # A refusal that says it was done saved the act, as a line refused at
    # the day's cap is saved and its run ends at once: the chat shows the
    # refusal and goes on, as you do. Any other refusal is a fault.
    if isinstance(found, Refusal) and found.effect != "done":
        raise AssertionError(f"the service refused {act}: {found}")
    you.to_type.remove(typed)
    you.typed.append(typed)
    return True


async def _typed_line(
    link: OwnerLink, you: YouAtTerminal, session: str | None, line: Line
) -> JsonObject | Refusal:
    if session is None and you.session_id is None:
        params = SessionStartParams(
            text=line.text, private=False, request_id=line.request_id
        )
        found = await link.act("session.start", owner_wire.to_wire(params))
        # A start the service's end cut off may have saved nothing, so it is
        # sent again as a start, never as a line to a session not there. The
        # request's id names the session, so both starts name the same one.
        if found != connection_ended():
            you.session_id = session_id_for(MAC_CHANNEL, line.request_id)
        return found
    to = session or you.session_id
    assert to is not None
    sent = SessionSendParams(session=to, text=line.text, request_id=line.request_id)
    return await link.act("session.send", owner_wire.to_wire(sent))


async def _stopped(
    link: OwnerLink, you: YouAtTerminal, session: str | None, stop: Stop
) -> JsonObject | Refusal:
    # As the chat's Ctrl-C does, only a run that is open is stopped.
    held = you.sessions.get(session or you.session_id or "")
    if held is None or held.run is None or held.state == "idle":
        return {}
    params = SessionStopParams(
        session=held.id, run=held.run, request_id=stop.request_id
    )
    return await link.act("session.stop", owner_wire.to_wire(params))


async def _answered(link: OwnerLink, answer: Answer) -> JsonObject | Refusal:
    question = answer.question
    proof = None
    if answer.answer == "yes" and question.level == "strong":
        # The terminal is on the Mac, which is shown the question's code.
        assert question.code is not None, f"{question.id} shows no code on the Mac"
        proof = CodeProof(code=question.code)
    params = QuestionAnswerParams(
        question=question.id,
        answer=answer.answer,
        shown=question.shown,
        proof=proof,
        request_id=answer.request_id,
    )
    found = await link.act("question.answer", owner_wire.to_wire(params))
    # A late answer, to a question that closed, changes nothing and says so.
    if isinstance(found, Refusal) and found.reason == "not_open":
        return {}
    return found


async def _applied(link: OwnerLink, you: YouAtTerminal, message: StreamMessage) -> bool:
    # Apply one message of the stream. False once the connection has ended.
    if isinstance(message, WatchCaughtUpParams):
        you.after_pos = max(you.after_pos, message.pos)
        return True
    if not isinstance(message, WatchChangesParams):
        return True
    for change in message.changes:
        if isinstance(change, SessionChange):
            you.sessions[change.session.id] = change.session
        elif isinstance(change, ItemChange) and not await _item_seen(
            link, you, change.session, change
        ):
            return False
    if not await _receipts_owed(link, you):
        return False
    # Only once all of it is applied, so a kill part way through has the
    # service send it again.
    you.after_pos = max(you.after_pos, message.pos)
    return True


async def _item_seen(
    link: OwnerLink, you: YouAtTerminal, session_id: str, change: ItemChange
) -> bool:
    item = change.item
    if isinstance(item, Question):
        _seen_asked(you, item)
        return True
    if not isinstance(item, ReplyItem) or item.out_id is None or item.held:
        return True
    if item.out_id in you.drawn:
        return True
    place = await _place_of(link, you, session_id)
    if place is None:
        return False
    if place != "mac":
        return True
    you.drawn.add(item.out_id)
    you.owed.append(Receipt(session_id, item, f"shown-{item.out_id}"))
    return True


async def _place_of(link: OwnerLink, you: YouAtTerminal, session_id: str) -> str | None:
    # The session's reply place, as its newest change said, or read now
    # for one whose change came before your first watch. None once the
    # connection has ended.
    held = you.sessions.get(session_id)
    if held is not None:
        return held.reply_place
    found = await link.read(
        "session.get", owner_wire.to_wire(SessionGetParams(session=session_id))
    )
    if found == connection_ended():
        return None
    assert not isinstance(found, Refusal), f"{session_id} was not given: {found}"
    read = owner_wire.read_result(SessionGetReturns, found)
    assert isinstance(read, SessionGetReturns), read
    you.sessions[session_id] = read.session
    return read.session.reply_place


async def _receipts_owed(link: OwnerLink, you: YouAtTerminal) -> bool:
    # Each receipt not taken yet, in the order drawn, each with the same
    # request id until it is answered. False once the connection has ended.
    for receipt in tuple(you.owed):
        out_id = receipt.reply.out_id
        found = await link.act(
            "delivery.shown", {"out_id": out_id, "request_id": receipt.request_id}
        )
        if found == connection_ended():
            return False
        if isinstance(found, Refusal) and found.reason == "no_such":
            # A new request, as the app makes: this one has its answer.
            again = replace(receipt, request_id=you.request_id(f"shown-{out_id}"))
            you.owed[you.owed.index(receipt)] = again
            continue
        assert not isinstance(found, Refusal), f"{out_id}'s receipt: {found}"
        you.owed.remove(receipt)
        you.shown(receipt.session, receipt.reply)
    return True


def _seen_asked(you: YouAtTerminal, question: Question) -> None:
    # Only a question open on the Mac is yours to answer here, and only
    # once, however often it comes.
    if question.ending is not None or question.asked_on != "mac":
        return
    if question.id in you.asks_seen:
        return
    you.asks_seen.add(question.id)
    you.add(you.asked(question))
