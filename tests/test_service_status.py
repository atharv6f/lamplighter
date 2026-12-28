"""The service's status, gathered from the store and from every lane."""

import asyncio
import dataclasses
from datetime import UTC, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from lamplighter.adapters.in_memory import (
    InMemoryEventLog,
    InMemoryInbox,
    InMemoryJobLedger,
)
from lamplighter.app.service_status import (
    AskedKept,
    StatusParts,
    facts_of,
    link_status,
    status_of,
)
from lamplighter.core import (
    Asking,
    DailyCaps,
    DayCaps,
    Held,
    JobSessions,
    OpenQuestions,
    ReadySessions,
    Sender,
    StatusFacts,
)
from lamplighter.core.conversation_routing import OpenQuestion
from lamplighter.core.reply_places import ReplyPlaces
from lamplighter.core.sender import SenderParts
from lamplighter.ports import (
    USER_MESSAGE,
    ApprovalAsk,
    Channel,
    Event,
    EventLog,
    Failure,
    NewEvent,
    Outbound,
    out_id_for,
)
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, History
from tests.saved_jobs_kit import NoJobs
from tests.store_samples import inbound
from tests.test_day_tally import FailingTail
from tests.test_request_moves import UNTIL, closed, waiting
from tests.test_taken_back_lanes import TakingBack
from tests.undo_kit import seed

ASK = ApprovalAsk("ap-1", "wait 1", None, UNTIL)

# Where the status says the log is.
MADE_UP_LOG = "~/Library/Logs/Lamplighter/made-up/service.log"


def no_channel(channel: str, session_id: str) -> Channel | None:
    del channel, session_id
    return None


def test_the_status_names_the_run_working_in_each_lane() -> None:
    loop = in_memory(ModelByRequest(in_order()))
    seed(loop, History("sess-b").start().events)
    seed(loop, History("sess-a").start(native_id="m2").events)
    chat_ready, code_ready = ReadySessions(), ReadySessions()
    chat_ready.begin("sess-b")
    code_ready.begin("sess-a")
    channels = ReplyPlaces(loop.log, JobSessions(InMemoryJobLedger()))
    parts = StatusParts(
        log=loop.log,
        inbox=loop.inbox,
        outbox=loop.outbox,
        places=channels,
        clock=loop.clock,
        zone=lambda: ZoneInfo("UTC"),
        caps=DailyCaps(
            loop.log, loop.clock, Held(DayCaps(3_000_000, 100)), lambda: ZoneInfo("UTC")
        ),
        readies=(chat_ready, code_ready),
        questions=OpenQuestions(),
        sender=Sender(
            SenderParts(loop.outbox, loop.log, loop.clock, channels, no_channel)
        ),
        up_since=datetime(2026, 11, 26, 7, 0, tzinfo=UTC),
        telegram=None,
        heartbeat=None,
        health=None,
        jobs=NoJobs(),
        # Handed on to the text as it was counted at the start.
        unused_copies=2,
        paused_since=None,
        asked=AskedKept(),
    )
    text = asyncio.run(status_of(parts, safe_mode=False, leaves_mac=False))
    assert (
        "At the start, no open run was working in 2 workspaces."
        " lamplighter code list shows them."
    ) in text.splitlines()
    working = [line for line in text.splitlines() if line.startswith("Working:")]
    assert [line.split(",")[0] for line in working] == [
        "Working: sess-b",
        "Working: sess-a",
    ]


def _parts(caps_log: EventLog | None = None) -> StatusParts:
    # An idle service on in-memory stores. `caps_log` is the log the day's
    # caps read, the service's own when None.
    loop = in_memory(ModelByRequest(in_order()))
    channels = ReplyPlaces(loop.log, JobSessions(InMemoryJobLedger()))
    return StatusParts(
        log=loop.log,
        inbox=loop.inbox,
        outbox=loop.outbox,
        places=channels,
        clock=loop.clock,
        zone=lambda: ZoneInfo("UTC"),
        caps=DailyCaps(
            caps_log or loop.log,
            loop.clock,
            Held(DayCaps(3_000_000, 100)),
            lambda: ZoneInfo("UTC"),
        ),
        readies=(ReadySessions(), ReadySessions()),
        questions=OpenQuestions(),
        sender=Sender(
            SenderParts(loop.outbox, loop.log, loop.clock, channels, no_channel)
        ),
        up_since=datetime(2026, 11, 26, 7, 0, tzinfo=UTC),
        telegram=None,
        heartbeat=None,
        health=None,
        jobs=NoJobs(),
        unused_copies=0,
        paused_since=None,
        asked=AskedKept(),
    )


def test_safe_mode_counts_the_messages_it_keeps_for_later() -> None:
    parts = _parts()

    async def scene() -> tuple[StatusFacts | Failure, StatusFacts | Failure]:
        for native_id in ("m1", "m2"):
            accepted = await parts.inbox.accept(inbound(native_id))
            assert not isinstance(accepted, Failure), accepted
        return (
            await facts_of(parts, safe_mode=True, leaves_mac=False),
            await facts_of(parts, safe_mode=False, leaves_mac=False),
        )

    safe, serving = asyncio.run(scene())
    assert isinstance(safe, StatusFacts) and isinstance(serving, StatusFacts)
    assert safe.kept_messages == 2
    # Out of safe mode a lane takes them, so none is kept.
    assert serving.kept_messages == 0


def test_a_message_you_took_back_is_no_longer_counted_kept() -> None:
    parts = _parts()
    assert isinstance(parts.inbox, InMemoryInbox)
    parts = dataclasses.replace(parts, inbox=TakingBack(parts.inbox, {"m1"}))

    async def scene() -> StatusFacts | Failure:
        for native_id in ("m1", "m2"):
            accepted = await parts.inbox.accept(inbound(native_id))
            assert not isinstance(accepted, Failure), accepted
        return await facts_of(parts, safe_mode=True, leaves_mac=False)

    safe = asyncio.run(scene())
    assert isinstance(safe, StatusFacts) and safe.kept_messages == 1


def test_the_status_reads_your_zone_each_time_it_is_given() -> None:
    zones = [ZoneInfo("UTC")]
    parts = dataclasses.replace(_parts(), zone=lambda: zones[0])
    first = asyncio.run(status_of(parts, safe_mode=False, leaves_mac=False))
    zones[0] = ZoneInfo("Asia/Tokyo")
    second = asyncio.run(status_of(parts, safe_mode=False, leaves_mac=False))
    assert "Nov 26, 7:00 AM" in first and "Nov 26, 4:00 PM" in second


def test_a_failed_read_is_given_back_and_the_text_says_so() -> None:
    parts = _parts(FailingTail({}, 200_000))
    found = asyncio.run(facts_of(parts, safe_mode=False, leaves_mac=False))
    assert isinstance(found, Failure)
    text = asyncio.run(status_of(parts, safe_mode=False, leaves_mac=False))
    assert text == "The status could not be read: made up"


def test_the_link_s_status_counts_the_replies_waiting_on_the_mac() -> None:
    parts = _parts()
    at = "2026-11-26T07:00:00.000Z"
    started = NewEvent("session_started", 1, {"channel": "mac"}, at)
    # A terminal's chat is shown on the Mac too, so its reply waits there.
    terminal = NewEvent("session_started", 1, {"channel": "terminal"}, at)
    # A phone chat's replies are pushed to it, so no client waits on them.
    phone = NewEvent("session_started", 1, {"channel": "telegram"}, at)

    def reply(session_id: str) -> Outbound:
        return Outbound(
            out_id=out_id_for(session_id, 1),
            session_id=session_id,
            kind="reply",
            text="Made up.",
        )

    async def scene() -> int:
        assert await parts.log.append("sess-a", [started], 0) == 1
        assert await parts.log.append("sess-t", [terminal], 0) == 1
        assert await parts.log.append("sess-p", [phone], 0) == 1
        assert await parts.outbox.enqueue(reply("sess-t")) is None
        assert await parts.outbox.enqueue(reply("sess-p")) is None
        kinds: tuple[Literal["reply", "notice"], ...] = ("reply", "notice", "reply")
        for seq, kind in enumerate(kinds, start=2):
            out = Outbound(
                out_id=out_id_for("sess-a", seq),
                session_id="sess-a",
                kind=kind,
                text="Made up.",
            )
            assert await parts.outbox.enqueue(out) is None
        status = await link_status(
            parts, safe_mode=False, reading=False, keep_here=False, log=MADE_UP_LOG
        )
        assert not isinstance(status, Failure), status
        return status.results_waiting

    assert asyncio.run(scene()) == 3


class WholeReads(InMemoryEventLog):
    """A log that keeps the id of each session read from its start."""

    def __init__(self) -> None:
        """Start with none read."""
        super().__init__({}, 200_000)
        self.whole: list[str] = []

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        """Note a read of the whole session, and pass each read on."""
        if after_seq == 0:
            self.whole.append(session_id)
        return await super().read(session_id, after_seq)


def test_a_question_that_waits_is_read_whole_once_until_something_is_saved() -> None:
    history, log = waiting(), WholeReads()
    parts = dataclasses.replace(_parts(), log=log)
    parts.questions.put(SESSION, "mac", question_of(SESSION))

    async def asking() -> tuple[Asking, ...]:
        facts = await facts_of(parts, safe_mode=False, leaves_mac=False)
        assert isinstance(facts, StatusFacts)
        return facts.asking

    async def scene() -> None:
        assert not isinstance(await log.append(SESSION, saved(history), 0), Failure)
        asked = (Asking("wait", SESSION, UNTIL, "ap-1"),)
        assert await asking() == asked
        assert await asking() == asked
        assert log.whole == [SESSION]
        # Your answer is saved before the workers let go of the question.
        before = len(history.events)
        closed(history, "approval_expired")
        newer = saved(history)[before:]
        assert not isinstance(await log.append(SESSION, newer, before), Failure)
        assert await asking() == ()
        parts.questions.remove(SESSION)
        assert await asking() == ()

    asyncio.run(scene())


class DeletedLog(InMemoryEventLog):
    """A log whose sessions can be taken away, as a delete does."""

    def __init__(self) -> None:
        """Start with all sessions there."""
        super().__init__({}, 200_000)
        self.gone = False

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        """Give no events once the sessions are deleted."""
        return () if self.gone else await super().read(session_id, after_seq)


def test_a_question_whose_session_was_deleted_is_not_shown_again() -> None:
    # The workers let go of a question a moment after its run ended, and the session
    # can be deleted in between.
    log, kept = DeletedLog(), AskedKept()
    question = OpenQuestion("mac", SESSION, ASK, SESSION)

    async def scene() -> None:
        assert not isinstance(await log.append(SESSION, saved(waiting()), 0), Failure)
        asked = await kept.now(log, [question])
        assert asked == (Asking("wait", SESSION, UNTIL, "ap-1"),)
        log.gone = True
        assert await kept.now(log, [question]) == ()

    asyncio.run(scene())


def test_a_helpers_question_is_named_by_the_session_you_talk_to() -> None:
    log = WholeReads()
    question = OpenQuestion("mac", SESSION, ASK, "sess-you")

    async def scene() -> None:
        assert not isinstance(await log.append(SESSION, saved(waiting()), 0), Failure)
        asked = await AskedKept().now(log, [question])
        assert asked == (Asking("wait", "sess-you", UNTIL, "ap-1"),)

    asyncio.run(scene())


def question_of(session_id: str) -> Outbound:
    return Outbound(
        out_id=out_id_for(session_id, 1),
        session_id=session_id,
        kind="approval_request",
        text="May it wait?",
        approval=ASK,
    )


def saved(history: History) -> list[NewEvent]:
    return [
        NewEvent(
            type=event.type,
            v=event.v,
            payload=event.payload,
            at=event.at,
            run_id=event.run_id,
            # Only a message of yours comes with an id of its own.
            event_id=event.event_id if event.type == USER_MESSAGE else None,
        )
        for event in history.events
    ]
