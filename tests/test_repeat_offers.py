"""The chat's offer to keep going, made beside made-up chats in a real store."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.sqlite import SqliteDeletedStore, SqliteJobStore
from lamplighter.app import service
from lamplighter.app.link import ACTS
from lamplighter.app.link.session_now import SessionNow, session_now
from lamplighter.app.offer_marks import LookedAt, offer_book
from lamplighter.app.offers import AskModel
from lamplighter.app.repeat_offers import RepeatOffers, RepeatParts
from lamplighter.core import Reply, RightOfWay
from lamplighter.core.event_types import (
    READ_VERSION,
    REPEAT_DECLINED,
    REPEAT_OFFERED,
    REPLY_READY,
)
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    ErrorEvent,
    Failure,
    Inbound,
    JsonObject,
    Message,
    ModelRequest,
    NewEvent,
    Sender,
    StopEvent,
    TextPart,
    inbound_event_id,
    side_log_id,
    utc_text,
)
from lamplighter.ports.owner_records import (
    RepeatOffer,
    Session,
    SessionDeclineOfferParams,
    SessionSendParams,
)
from scripts.made_up_jobs import jobs_in, set_jobs
from tests.link.act_kit import refused
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.feeds import StillClock
from tests.link.test_set_model import RUN_DONE, RUN_START
from tests.service_kit import ended, served, stop_politely, until

# A Friday.
FRIDAY = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
INVOICES = "Which invoices are open in the books?"
OPEN = "List the invoices that are open in the books"
GOES_ON = '{"next": "List the open invoices", "needs": "", "over_when": ""}'
ENDS = '{"next": "x", "needs": "", "over_when": "your books are closed"}'
NEEDS = '{"next": "x", "needs": "which invoice", "over_when": ""}'
# The next run of a chat, as your next message begins it.
BEGUN = NewEvent(
    RUN_STARTED,
    READ_VERSION[RUN_STARTED],
    {**RUN_START, "kept_here": False},
    utc_text(FRIDAY),
    run_id="next",
)


def answered(text: str) -> Reply:
    message = Message(role="assistant", parts=(TextPart(text),))
    return Reply(message, None, StopEvent("end", "stop", None, 0))


async def _nothing() -> None:
    """Let nothing happen while the model answers."""


class Desk:
    """A service's offers over a store of made-up chats, and a made-up model."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.bench: ChatBench = chat_bench(folder)
        # A sleep on it never ends, so no look runs out of time.
        self.clock = StillClock()
        self.paused = False
        self.way = RightOfWay(lambda: None, lambda: self.paused)
        self.reply = answered(GOES_ON)
        self.asked: list[str] = []
        self.meanwhile: Callable[[], Awaitable[object]] = _nothing
        self.no_model: Failure | None = None
        self.shown = 0
        self._runs = 0
        self.start()

    def start(self) -> None:
        """Begin again, as a new service does."""
        self.offers = RepeatOffers(self._parts())

    def _parts(self) -> RepeatParts:
        async def model() -> AskModel | Failure:
            return self.no_model or self._answer

        def shown() -> None:
            self.shown += 1

        bench = self.bench
        return RepeatParts(
            log=bench.log,
            acts=bench.acts,
            jobs=SqliteJobStore(bench.connection),
            deleted=SqliteDeletedStore(bench.connection),
            outside=bench.context.feed.parts.outside,
            book=offer_book(self.folder),
            model=model,
            way=self.way,
            clock=self.clock,
            zone=lambda: UTC,
            lock=asyncio.Lock(),
            saved=shown,
        )

    async def _answer(self, request: ModelRequest) -> Reply:
        (part,) = request.messages[0].parts
        assert isinstance(part, TextPart)
        self.asked.append(part.text)
        await self.meanwhile()
        # Lets a chat that calls for the model be heard.
        for _ in range(3):
            await asyncio.sleep(0)
        return self.reply

    def tried(self, *wanted: bool) -> None:
        """Mark these repeats of the silent try."""
        for number, mark in enumerate(wanted):
            row = LookedAt("", f"s-{number}", "r", "2026-12-01", "repeat", mark)
            assert offer_book(self.folder).append(row) is None

    def at(self, wall: datetime) -> None:
        """Move the time, for the service and for the store alike."""
        self.clock.wall = self.bench.clock.wall = wall

    def chat(self, session: str, text: str, at: datetime) -> str:
        """Save a chat of one message with its reply, and give the run's id."""
        self.at(at)
        self.bench.started(session)
        return self.message(session, text)

    def message(self, session: str, text: str, answers: str | None = None) -> str:
        """Save a run that answers one more message."""
        self._runs += 1
        name, at = f"r-{self._runs}", utc_text(self.bench.clock.wall)
        self.bench.save(
            session, RUN_STARTED, {**RUN_START, "kept_here": False}, run_id=name
        )
        inbound = Inbound(
            channel="mac",
            native_id=name,
            conversation=session,
            sender=Sender(id="local", verified=True),
            kind="message",
            text=text,
            sent_at=at,
            received_at=at,
            answers=answers,
        )
        self.bench.save(
            session,
            USER_MESSAGE,
            user_message_payload(inbound),
            run_id=name,
            event_id=inbound_event_id("mac", name),
        )
        ready: JsonObject = {"text": "Three.", "held": False, "run_reason": "done"}
        self.bench.save(session, REPLY_READY, ready, run_id=name)
        self.bench.save(session, RUN_END, RUN_DONE, run_id=name)
        return name

    def look(self) -> Failure | None:
        found = run(self.offers.look())
        assert found is None or isinstance(found, Failure)
        return found

    def three_fridays(self, last: str = "chat-3") -> str:
        """Ask the same on three Fridays, the last while the service runs."""
        self.chat("chat-1", INVOICES, FRIDAY - timedelta(days=14))
        self.chat("chat-2", OPEN, FRIDAY - timedelta(days=7))
        self.at(FRIDAY - timedelta(hours=1))
        self.look()
        return self.chat(last, INVOICES, FRIDAY)

    def session(self, name: str = "chat-3") -> Session:
        head = run(self.bench.log.head())
        assert isinstance(head, int)
        found = run(session_now(self.bench.context, name, head))
        assert isinstance(found, SessionNow)
        return found.session

    def offer(self, name: str = "chat-3") -> RepeatOffer | None:
        return self.session(name).offer

    def saved_offers(self, name: str = "chat-3") -> list[JsonObject]:
        events = self.bench.events(side_log_id(name))
        return [event.payload for event in events if event.type == REPEAT_OFFERED]

    def act(self, method: str, params: object) -> object:
        return run(self.bench.runner(ACTS).run(method, params, CLIENT))


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    made = Desk(tmp_path)
    made.tried(True, True, True, True)
    return made


def test_the_third_friday_gets_one_offer_under_its_reply(desk: Desk) -> None:
    run_id = desk.three_fridays()
    assert desk.look() is None
    assert desk.asked == [f"- {INVOICES}\n- {OPEN}\n- {INVOICES}"]
    offer = desk.offer()
    assert offer is not None
    assert (offer.weekday, offer.times, offer.until) == ("Friday", 3, None)
    assert offer.yes.text == "Yes, do this every Friday from now on."
    assert desk.saved_offers()[0]["run"] == run_id
    assert desk.shown == 1
    desk.look()
    assert len(desk.asked) == 1 and len(desk.saved_offers()) == 1


def test_what_ends_is_offered_until_its_end(desk: Desk) -> None:
    desk.reply = answered(ENDS)
    desk.three_fridays()
    desk.look()
    offer = desk.offer()
    assert offer is not None and offer.until is not None
    assert (offer.until.text, offer.until.source) == ("your books are closed", "model")
    assert offer.yes.text == "Yes, do this every Friday until your books are closed."


def test_nothing_is_offered_or_asked_before_the_silent_try_has_worked(
    tmp_path: Path,
) -> None:
    desk = Desk(tmp_path)
    desk.tried(True, True, True)
    desk.three_fridays()
    desk.look()
    assert desk.asked == [] and desk.offer() is None


@pytest.mark.parametrize("reply", [NEEDS, "Every week, sure."])
def test_what_needs_you_or_cannot_be_read_is_not_offered(
    desk: Desk, reply: str
) -> None:
    desk.reply = answered(reply)
    desk.three_fridays()
    desk.look()
    desk.message("chat-3", "And last month's?")
    desk.look()
    assert len(desk.asked) == 1 and desk.offer() is None


def test_your_next_message_takes_the_offer_away(desk: Desk) -> None:
    desk.three_fridays()
    desk.look()
    desk.message("chat-3", "Thanks")
    assert desk.offer() is None


def test_an_offer_that_comes_after_your_next_message_is_not_made(desk: Desk) -> None:
    desk.three_fridays()
    desk.meanwhile = lambda: desk.bench.log.append("chat-3", [BEGUN], 5)
    desk.look()
    assert len(desk.asked) == 1 and desk.saved_offers() == []
    assert len(desk.bench.events("chat-3")) == 6


def test_a_message_that_lands_as_the_offer_is_saved_takes_it_back(desk: Desk) -> None:
    desk.three_fridays()
    acts, save = desk.bench.acts, desk.bench.acts.save

    async def after_a_message(*given: Any) -> Any:
        await desk.bench.log.append("chat-3", [BEGUN], 5)
        return await save(*given)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(acts, "save", after_a_message)
        assert desk.look() is None
    assert desk.saved_offers() == []


def test_a_chat_that_needs_the_model_goes_first_and_the_look_comes_after(
    desk: Desk,
) -> None:
    desk.three_fridays()
    desk.way.take()
    desk.look()
    assert desk.asked == []
    desk.way.give_back()

    async def takes() -> None:
        desk.way.take()

    desk.meanwhile = takes
    desk.look()
    assert desk.saved_offers() == []
    desk.meanwhile = _nothing
    desk.way.give_back()
    desk.look()
    assert len(desk.asked) == 2 and desk.offer() is not None


def test_nothing_is_asked_while_you_have_the_work_paused(desk: Desk) -> None:
    desk.three_fridays()
    desk.paused = True
    desk.way.look_at_pause()
    desk.look()
    assert desk.asked == []


def test_what_you_typed_in_a_deleted_chat_is_not_used(desk: Desk) -> None:
    desk.three_fridays()
    desk.bench.deleted("chat-1")
    desk.look()
    assert desk.asked == [] and desk.offer() is None


def test_a_request_that_a_job_does_is_not_offered(desk: Desk) -> None:
    desk.three_fridays()
    jobs = (
        f'zone = "UTC"\n[[jobs]]\nid = "books"\nevery_minutes = 30\nbrief = "{OPEN}"\n'
    )
    asyncio.run(set_jobs(desk.bench.connection, jobs_in(jobs)))
    desk.look()
    assert desk.asked == []


def test_a_model_that_is_away_is_asked_once_and_told(desk: Desk) -> None:
    desk.three_fridays()
    down = Failure(kind="unavailable", effect="none", message="Down.", source="made up")
    desk.no_model = down
    assert desk.look() == down
    assert desk.look() is None
    assert desk.offer() is None


def test_a_failed_call_offers_nothing(desk: Desk) -> None:
    failure = Failure(kind="timeout", effect="none", message="Slow.", source="made up")
    message = Message(role="assistant", parts=())
    desk.reply = Reply(message, None, ErrorEvent(failure, None, 0))
    desk.three_fridays()
    assert desk.look() == failure
    assert desk.offer() is None


def test_the_same_request_is_not_offered_again_after_a_restart(desk: Desk) -> None:
    desk.three_fridays()
    desk.look()
    # A new service reads its offers back from the log.
    desk.start()
    desk.at(FRIDAY + timedelta(days=6))
    desk.look()
    desk.chat("chat-4", INVOICES, FRIDAY + timedelta(days=7))
    desk.look()
    assert len(desk.asked) == 1 and desk.offer("chat-4") is None


def decline(desk: Desk, offer: str) -> object:
    params = SessionDeclineOfferParams(
        session="chat-3", offer=offer, request_id=f"req-{desk.bench.requests()}"
    )
    return desk.act("session.decline_offer", params)


def test_not_now_takes_the_offer_away_for_good(desk: Desk) -> None:
    desk.three_fridays()
    desk.look()
    offer = desk.offer()
    assert offer is not None
    assert refused(decline(desk, "another-offer"), "not_open")
    found = decline(desk, offer.id)
    assert isinstance(found, dict) and desk.offer() is None
    (declined,) = [
        event
        for event in desk.bench.events(side_log_id("chat-3"))
        if event.type == REPEAT_DECLINED
    ]
    assert declined.v == READ_VERSION[REPEAT_DECLINED]
    assert declined.payload["offer"] == offer.id
    assert refused(decline(desk, offer.id), "not_open")


def test_a_yes_is_the_offers_own_message_and_nothing_else(desk: Desk) -> None:
    desk.three_fridays()
    desk.look()
    offer = desk.offer()
    assert offer is not None

    def send(text: str, request: str) -> object:
        return desk.act(
            "session.send",
            SessionSendParams(
                session="chat-3", text=text, answers=offer.id, request_id=request
            ),
        )

    assert refused(send("Do it every hour", "a"), "bad_request")
    assert isinstance(send(offer.yes.text, "b"), dict)
    assert desk.bench.rows() == [("mac", "chat-3", offer.yes.text)]
    # One press is on its way, so a second one changes nothing.
    assert refused(send(offer.yes.text, "c"), "not_open")
    desk.message("chat-3", offer.yes.text, answers=offer.id)
    assert desk.offer() is None
    assert refused(send(offer.yes.text, "d"), "not_open")


def test_the_service_asks_for_the_model_on_this_mac_of_the_version_in_use(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given: list[RepeatParts] = []

    def noted(parts: RepeatParts) -> RepeatOffers:
        given.append(parts)
        return RepeatOffers(parts)

    monkeypatch.setattr(service, "RepeatOffers", noted)
    made = served(short_tmp)

    async def scene() -> object:
        running = asyncio.ensure_future(service.run_service(made.config, made.parts))
        await until(lambda: bool(given), "start its look for offers")
        found = await given[0].model()
        stop_politely()
        assert await ended(running) == 0
        return found

    # A way to ask it, and no failure.
    assert callable(asyncio.run(scene()))
