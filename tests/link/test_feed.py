"""The feed: each saved event read once, folded, and handed to every listener."""

import asyncio
import logging
from collections.abc import Coroutine, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import pytest

from lamplighter.adapters import NotifyingLog
from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.app.link.feed import BATCH, KEEP_UP_S, Feed, FeedParts
from lamplighter.app.link.tell import Told, notice_change
from lamplighter.core.chat_session import Wake
from lamplighter.core.event_types import (
    NOTICE_SAVED,
    SESSION_BROUGHT_BACK,
    SESSION_DELETED,
    SESSION_STARTED,
)
from lamplighter.core.link import Outside, ServiceNow, SessionFold
from lamplighter.ports import (
    Event,
    EventLog,
    Failure,
    ToolCallPart,
    service_session_id,
)
from lamplighter.ports import owner_records as records
from tests.fake_clock import FakeClock
from tests.link.feeds import StillClock, save_made
from tests.link.made_events import SESSION, Log

OTHER = "o" * 64
CALM = ServiceNow(
    safe=False, waiting=frozenset(), carried=frozenset(), proofs=("presence", "code")
)
FAILED = Failure(kind="fatal", effect="none", message="made-up", source="test")


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


@dataclass
class World:
    """A log, a feed reading it, and what one listener heard."""

    clock: FakeClock = field(default_factory=FakeClock)
    service: ServiceNow | Failure = CALM
    heard: list[records.WatchChangesParams] = field(
        default_factory=list[records.WatchChangesParams]
    )
    wake: Wake = field(default_factory=Wake)
    inner: EventLog = field(default_factory=lambda: InMemoryEventLog({}, 100_000))
    outside_fails: bool = False
    service_looks: int = 0
    # How many own events each look outside was given.
    looked_up: list[int] = field(default_factory=list[int])
    # How many batches the feed said it folded.
    folded: int = 0

    def __post_init__(self) -> None:
        self.log = NotifyingLog(self.inner, self.wake.wake)

    def feed(self, place: int = 0) -> Feed:
        parts = FeedParts(
            log=self.log,
            wake=self.wake,
            clock=self.clock,
            outside=self._outside,
            service_now=self._service_now,
            folded=self._folded,
        )
        made = Feed(parts, place)
        made.join(self.heard.append)
        return made

    async def save(self, *events: Event) -> None:
        await save_made(self.log, *events)

    async def _outside(
        self, session_id: str, own: Sequence[Event]
    ) -> Outside | Failure:
        self.looked_up.append(len(own))
        if self.outside_fails:
            return FAILED
        # Made up: a session whose own log has begun sends to the phone.
        return Outside(place="phone") if own else Outside()

    async def _service_now(self) -> ServiceNow | Failure:
        self.service_looks += 1
        return self.service

    def _folded(self) -> None:
        self.folded += 1


def kinds(message: records.WatchChangesParams) -> list[str]:
    return [change.kind for change in message.changes]


def test_each_event_is_handed_on_once_with_its_place_and_the_state_now() -> None:
    world, log = World(), Log()
    started = log.started()

    async def steps() -> Feed:
        feed = world.feed()
        await world.save(started, log.message("Plan my week."))
        assert await feed.step() is False
        # A step with nothing new hands nothing on, and asks the service
        # nothing.
        assert await feed.step() is False
        assert world.service_looks == 1
        return feed

    feed = run(steps())
    assert [message.pos for message in world.heard] == [1, 2]
    assert [kinds(message) for message in world.heard] == [
        ["session"],
        ["item", "session"],
    ]
    first = world.heard[0].changes[0]
    assert isinstance(first, records.SessionChange)
    assert first.session.state == "idle"
    assert world.heard[0].at == started.at
    assert feed.place == 2


def test_the_feed_says_it_folded_after_each_batch_of_events_and_only_then() -> None:
    # A saved event may move a collection's mark, so the marks it can move
    # are gathered again after each batch. A step that only keeps a
    # client's place up to date folded nothing.
    world, log = World(), Log()

    async def steps() -> list[int]:
        feed = world.feed()
        await world.save(log.started(), log.asked_model())
        await feed.step()
        after_events = world.folded
        world.clock.seconds += KEEP_UP_S
        await feed.step()
        return [after_events, world.folded, len(world.heard)]

    assert run(steps()) == [1, 1, 2]


def test_the_state_sent_is_the_service_s_now_for_every_message_of_the_batch() -> None:
    world, log = World(), Log()
    world.service = ServiceNow(
        safe=True, waiting=frozenset({SESSION}), carried=frozenset(), proofs=()
    )

    async def steps() -> None:
        feed = world.feed()
        await world.save(log.started())
        await feed.step()

    run(steps())
    [change] = world.heard[0].changes
    assert isinstance(change, records.SessionChange)
    assert change.session.state == "kept"


def test_a_session_met_first_after_the_start_is_folded_from_its_whole_log() -> None:
    world, log = World(), Log()
    call = ToolCallPart(id="call-1", name="put", arguments={"path": "notes.md"})

    async def steps() -> None:
        # Saved before the feed starts, so the feed starts after them.
        await world.save(log.started(), log.run(), log.asked_model())
        await world.save(log.replied(call))
        feed = world.feed(place=4)
        await world.save(log.question(reply_seq=4))
        await feed.step()

    run(steps())
    # The question names the call of a reply the feed never read itself.
    [message] = world.heard
    assert message.pos == 5
    question = next(
        change.item
        for change in message.changes
        if isinstance(change, records.ItemChange)
    )
    assert isinstance(question, records.Question)
    assert question.ending is None
    # Filled as sent: an open question that a press answers takes no proof.
    assert question.accepts == ()


def test_an_event_of_a_side_log_goes_to_its_session() -> None:
    world, log = World(), Log()

    async def steps() -> None:
        feed = world.feed()
        await world.save(log.started(), log.mode("read_only", None))
        await feed.step()

    run(steps())
    change = world.heard[1].changes[0]
    assert isinstance(change, records.SessionChange)
    assert change.session.mode == "read_only"


def test_an_event_the_fold_cannot_place_is_noted_and_sends_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    world, log, other = World(), Log(), Log(session=OTHER)
    # A side log's event that names another session than the side log's.
    made = log.mode("read_only", None)
    stray = replace(made, payload={**made.payload, "session": OTHER})

    async def steps() -> Feed:
        feed = world.feed()
        await world.save(log.started(), other.started(), stray)
        await feed.step()
        return feed

    with caplog.at_level(logging.WARNING):
        feed = run(steps())
    assert [message.pos for message in world.heard] == [1, 2]
    assert "could not place event" in caplog.text
    assert feed.place == 3


def test_a_session_with_no_session_started_first_is_noted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    world, log = World(), Log()

    async def steps() -> None:
        feed = world.feed()
        await world.save(log.message("No start before me."))
        await feed.step()

    with caplog.at_level(logging.WARNING):
        run(steps())
    assert world.heard == []
    assert "of type user_message" in caplog.text


def test_a_long_run_of_events_is_read_in_batches_with_no_wait_between() -> None:
    world, log = World(), Log()

    async def steps() -> list[bool | Failure]:
        feed = world.feed()
        await world.save(log.started())
        for second in range(BATCH):
            await world.save(log.mode("read_only" if second % 2 else "ask", None))
        return [await feed.step(), await feed.step()]

    assert run(steps()) == [True, False]
    assert [message.pos for message in world.heard] == list(range(1, BATCH + 2))


def test_a_place_passed_with_no_change_is_sent_with_no_changes_at_most_every_5_s() -> (
    None
):
    world, log = World(), Log()

    async def steps() -> None:
        feed = world.feed()
        await world.save(log.started(), log.asked_model())
        await feed.step()
        # The model's request changes nothing a client holds.
        assert [message.pos for message in world.heard] == [1]
        world.clock.seconds += KEEP_UP_S - 0.5
        await feed.step()
        assert [message.pos for message in world.heard] == [1]
        world.clock.seconds += 0.5
        await feed.step()
        await feed.step()

    run(steps())
    assert [(message.pos, message.changes) for message in world.heard[1:]] == [(2, ())]


def test_a_listener_hears_from_the_next_batch_on_and_not_after_it_leaves() -> None:
    world, log = World(), Log()
    late: list[records.WatchChangesParams] = []

    async def steps() -> None:
        feed = world.feed()
        await world.save(log.started())
        await feed.step()
        feed.join(late.append)
        await world.save(log.mode("ask", None))
        await feed.step()
        feed.leave(late.append)
        feed.leave(late.append)
        await world.save(log.mode("auto", "ask"))
        await feed.step()

    run(steps())
    assert [message.pos for message in late] == [2]
    assert [message.pos for message in world.heard] == [1, 2, 3]


def test_a_failed_read_of_the_log_ends_the_feed_with_its_failure() -> None:
    class FailingTail(InMemoryEventLog):
        async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
            return FAILED

    world = World(inner=FailingTail({}, 100_000))
    assert run(world.feed().run()) == FAILED


def test_a_failed_look_at_the_service_hands_nothing_on_and_keeps_the_place() -> None:
    world, log = World(), Log()
    world.service = FAILED

    async def steps() -> tuple[bool | Failure, int]:
        feed = world.feed()
        await world.save(log.started())
        return await feed.step(), feed.place

    assert run(steps()) == (FAILED, 0)
    assert world.heard == []


def test_the_feed_reads_as_soon_as_a_save_raises_its_flag() -> None:
    world, log = World(clock=StillClock()), Log()

    async def steps() -> None:
        feed = world.feed()
        feeding = asyncio.ensure_future(feed.run())
        await world.save(log.started())
        while not world.heard:
            await asyncio.sleep(0)
        feeding.cancel()

    run(asyncio.wait_for(steps(), 5))
    assert [message.pos for message in world.heard] == [1]


def test_wait_for_returns_once_the_feed_folds_an_event_that_makes_it_hold() -> None:
    world, log = World(clock=StillClock()), Log()

    async def steps() -> tuple[bool, bool]:
        feed = world.feed()
        await world.save(log.started())
        await feed.step()

        def read_only(state: SessionFold) -> bool:
            return state.changed_mode == "read_only"

        waiting = asyncio.ensure_future(feed.wait_for(SESSION, read_only, 30))
        await asyncio.sleep(0)
        await world.save(log.mode("ask", None))
        await feed.step()
        assert not waiting.done()
        await world.save(log.mode("read_only", "ask"))
        await feed.step()
        found = await waiting
        # Already true of the fold the feed holds: no wait.
        again = await feed.wait_for(SESSION, read_only, 30)
        return found, again

    assert run(asyncio.wait_for(steps(), 5)) == (True, True)


def test_wait_for_says_no_once_its_time_is_up() -> None:
    world, log = World(), Log()

    async def steps() -> bool:
        feed = world.feed()
        await world.save(log.started())
        await feed.step()
        return await feed.wait_for(SESSION, lambda state: state.run is not None, 2)

    assert run(steps()) is False
    assert world.clock.slept == [2]


def test_a_fold_asked_for_is_the_session_s_as_of_the_feed_s_place() -> None:
    world, log = World(), Log()

    async def steps() -> tuple[SessionFold | Failure, SessionFold | Failure]:
        await world.save(log.started())
        feed = world.feed(place=1)
        # Saved but not yet read by the feed, so not in the fold.
        await world.save(log.mode("read_only", None))
        before = await feed.fold_of(SESSION)
        await feed.step()
        return before, await feed.fold_of(SESSION)

    before, after = run(steps())
    assert isinstance(before, SessionFold) and isinstance(after, SessionFold)
    assert before.session is not None and before.changed_mode is None
    assert after.changed_mode == "read_only"


def test_a_step_takes_the_flag_down_so_the_feed_waits_for_the_next_save() -> None:
    world, log = World(), Log()

    async def steps() -> tuple[bool, bool]:
        feed = world.feed()
        await world.save(log.started())
        raised_by_the_save = world.wake.raised
        await feed.step()
        return raised_by_the_save, world.wake.raised

    assert run(steps()) == (True, False)


def test_a_session_whose_side_log_comes_first_is_looked_up_again_at_its_start() -> None:
    world, log = World(), Log()

    async def steps() -> None:
        feed = world.feed()
        # A mode saved with the message, before the session's first event.
        await world.save(log.mode("ask", None))
        await feed.step()
        await world.save(log.started(channel="terminal"))
        await feed.step()

    run(steps())
    assert world.looked_up == [0, 1]
    [change] = world.heard[0].changes
    assert isinstance(change, records.SessionChange)
    assert (change.session.reply_place, change.session.mode) == ("phone", "ask")


def test_a_fold_asked_for_before_its_session_starts_is_built_again_at_it() -> None:
    world, log = World(), Log()

    async def steps() -> None:
        feed = world.feed()
        unstarted = await feed.fold_of(SESSION)
        assert isinstance(unstarted, SessionFold) and unstarted.session is None
        await world.save(log.started(channel="terminal"))
        await feed.step()

    run(steps())
    assert world.looked_up == [0, 1]
    [change] = world.heard[0].changes
    assert isinstance(change, records.SessionChange)
    assert change.session.reply_place == "phone"


def test_a_failed_look_outside_hands_nothing_on_and_keeps_the_place() -> None:
    world, log = World(), Log()

    async def steps() -> tuple[bool | Failure, int, SessionFold | Failure]:
        feed = world.feed()
        await world.save(log.started())
        world.outside_fails = True
        stepped = await feed.step()
        return stepped, feed.place, await feed.fold_of(SESSION)

    stepped, place, fold_asked = run(steps())
    assert (stepped, place, fold_asked) == (FAILED, 0, FAILED)
    assert world.heard == []


def test_a_fold_built_while_a_step_moves_the_place_is_built_again() -> None:
    class HeldFirstRead(InMemoryEventLog):
        # The first read waits until the test lets it go, as a slow read
        # of the store would, so a whole step runs in between.
        gate = asyncio.Event()
        reads = 0

        async def read(
            self, session_id: str, after_seq: int
        ) -> tuple[Event, ...] | Failure:
            self.reads += 1
            if self.reads == 1:
                await self.gate.wait()
            return await super().read(session_id, after_seq)

    inner = HeldFirstRead({}, 100_000)
    world, log = World(inner=inner), Log()

    async def steps() -> tuple[SessionFold | Failure, SessionFold | Failure]:
        await world.save(log.started())
        feed = world.feed(place=1)
        await world.save(log.mode("read_only", None))
        asked = asyncio.ensure_future(feed.fold_of(SESSION))
        await asyncio.sleep(0)
        await feed.step()
        inner.gate.set()
        return await asked, await feed.fold_of(SESSION)

    found, kept = run(steps())
    # The fold read before the step is behind the place, so it is read again.
    assert isinstance(found, SessionFold) and isinstance(kept, SessionFold)
    assert (found.changed_mode, kept.changed_mode) == ("read_only", "read_only")


def test_a_deleted_session_s_fold_is_dropped_and_built_again_if_asked_for() -> None:
    # The fold holds the session's words, which the delete removed. Asked
    # for again, it is built from the log, as for a session never met.
    world, log = World(), Log()
    service = Log(session=service_session_id(), pos=10)

    async def steps() -> None:
        feed = world.feed()
        await world.save(log.started())
        await feed.step()
        assert not isinstance(await feed.fold_of(SESSION), Failure)
        deleted = {"session": SESSION, "events": 1}
        await world.save(
            service.started(channel="service"), service.own(SESSION_DELETED, deleted)
        )
        await feed.step()
        assert not isinstance(await feed.fold_of(SESSION), Failure)

    run(steps())
    # Looked up at the session's start, at the service's session, whose two
    # events were read in one batch, and once more for the deleted
    # session's fold.
    assert world.looked_up == [1, 2, 1]
    assert kinds(world.heard[-1]) == ["session_deleted"]


@pytest.mark.parametrize("batches", [1, 2])
def test_a_session_brought_back_is_sent_again_and_its_fold_is_kept(
    batches: int,
) -> None:
    world, log = World(), Log()
    service = Log(session=service_session_id(), pos=10)
    begun = service.started(channel="service")
    gone = service.own(SESSION_DELETED, {"session": SESSION, "events": 1})
    back = service.own(SESSION_BROUGHT_BACK, {"session": SESSION})

    async def steps() -> None:
        feed = world.feed()
        await world.save(log.started())
        await feed.step()
        for events in (
            ((begun, gone, back),) if batches == 1 else ((begun, gone), (back,))
        ):
            await world.save(*events)
            await feed.step()
        looked_up = len(world.looked_up)
        assert not isinstance(await feed.fold_of(SESSION), Failure)
        assert len(world.looked_up) == looked_up

    run(steps())
    assert kinds(world.heard[-2]) == ["session_deleted"]
    (sent,) = world.heard[-1].changes
    assert isinstance(sent, records.SessionChange)
    assert sent.session.id == SESSION


def _asking(log: Log, session: str, approval_id: str, **more: Any) -> list[Event]:
    # A session whose run asks one question, of the kind `more` gives.
    log.session = session
    events = [log.started(), log.run(), log.asked_model()]
    reply = log.replied(ToolCallPart(id="call-1", name="put", arguments={}))
    events += [reply, log.question(reply.seq, approval_id=approval_id, **more)]
    return events


def _key_notice(log: Log, kind: records.NoticeKind) -> list[Event]:
    # The service's own session, started, and one notice of `kind`.
    told = Told(kind=kind, text="Made up.", needs_you=False, about={"key": "k1"})
    change = notice_change(told, "n-1", "2026-12-01T09:00:00.000Z", False)
    assert change.service is not None
    log.session = service_session_id()
    started = log.own(SESSION_STARTED, change.service.started.payload)
    return [started, log.own(NOTICE_SAVED, change.service.events[0].payload)]


@pytest.mark.parametrize("kind", ["key_enrolled", "key_removed"])
def test_a_key_notice_sends_every_open_strong_question_again_with_the_proofs_now(
    kind: records.NoticeKind,
) -> None:
    world, log = World(), Log()
    strong = _asking(
        log, SESSION, "q-strong", code_reason="cannot_undo", action_class="irreversible"
    )
    press = _asking(log, OTHER, "q-press")
    notice = _key_notice(log, kind)
    world.service = replace(CALM, proofs=("signature",))

    async def steps() -> None:
        feed = world.feed()
        await world.save(*strong, *press)
        await feed.step()
        world.heard.clear()
        await world.save(*notice)
        await feed.step()

    run(steps())
    (message,) = [m for m in world.heard if m.pos == notice[-1].pos]
    items = [c for c in message.changes if isinstance(c, records.ItemChange)]
    questions = [c.item for c in items if isinstance(c.item, records.Question)]
    # Only the strong one, as it is sent now: a yes takes a signature alone.
    assert [(q.id, q.accepts) for q in questions] == [("q-strong", ("signature",))]
    assert [c.session for c in items if isinstance(c.item, records.Question)] == [
        SESSION
    ]


def test_a_watch_catching_up_past_a_key_notice_hears_the_questions_too() -> None:
    # A feed that starts behind the notice reads it as a watch that
    # catches up does, with folds of its own, built from the log.
    world, log = World(), Log()
    strong = _asking(
        log, SESSION, "q-strong", code_reason="cannot_undo", action_class="irreversible"
    )
    notice = _key_notice(log, "key_enrolled")

    async def steps() -> None:
        await world.save(*strong, *notice)
        await world.feed().step()

    run(steps())
    (message,) = [m for m in world.heard if m.pos == notice[-1].pos]
    sessions = [
        c.session
        for c in message.changes
        if isinstance(c, records.ItemChange) and isinstance(c.item, records.Question)
    ]
    assert sessions == [SESSION]


def test_another_notice_sends_no_question_again() -> None:
    world, log = World(), Log()
    strong = _asking(
        log, SESSION, "q-strong", code_reason="cannot_undo", action_class="irreversible"
    )
    notice = _key_notice(log, "phone")

    async def steps() -> None:
        await world.save(*strong, *notice)
        await world.feed().step()

    run(steps())
    (message,) = [m for m in world.heard if m.pos == notice[-1].pos]
    assert not any(
        isinstance(c, records.ItemChange) and isinstance(c.item, records.Question)
        for c in message.changes
    )


def test_a_feed_started_past_a_strong_question_builds_its_fold_for_a_key_notice() -> (
    None
):
    # The feed holds no fold of a session whose events came before its
    # place, so the question is found by folding that session's log.
    world, log = World(), Log()
    strong = _asking(
        log, SESSION, "q-strong", code_reason="cannot_undo", action_class="irreversible"
    )
    notice = _key_notice(log, "key_removed")

    async def steps() -> None:
        await world.save(*strong)
        feed = world.feed(place=strong[-1].pos)
        await world.save(*notice)
        await feed.step()

    run(steps())
    (message,) = [m for m in world.heard if m.pos == notice[-1].pos]
    sessions = [
        c.session
        for c in message.changes
        if isinstance(c, records.ItemChange) and isinstance(c.item, records.Question)
    ]
    assert sessions == [SESSION]
