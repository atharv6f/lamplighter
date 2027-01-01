"""A client's watch: its snapshot, its catch-up to the feed, and its end."""

import asyncio
import dataclasses
import inspect
import random
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import NotifyingInbox, NotifyingLog
from lamplighter.adapters.in_memory import (
    InMemoryEventLog,
    InMemoryInbox,
    InMemoryJobLedger,
    InMemoryRolloutLedger,
)
from lamplighter.app.link import (
    ATTENTION,
    MARKS,
    MOVED_BY_EVENTS,
    Feed,
    FeedParts,
    HelloFacts,
    JobsParts,
    LinkContext,
    LinkService,
    OwnParts,
    SignalHub,
)
from lamplighter.app.link import stream as stream_module
from lamplighter.core import PROOFS_WITHOUT_A_KEY, Wake
from lamplighter.core.link import Outside, ServiceNow, status_record
from lamplighter.core.occurrence_facts import facts_of
from lamplighter.ports import (
    APPROVAL_ANSWERED,
    JOBS_CHANNEL,
    Event,
    Failure,
    FollowUp,
    Inbound,
    OccurrenceRow,
    Sender,
    SubRunOrigin,
    ToolCallPart,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import OwnerLink, Refusal, StreamMessage, Watch
from lamplighter.ports.owner_records import ClientInfo, LinkHelloParams, OwnerFacts
from tests.link.feeds import StillClock, save_made
from tests.link.made_events import SESSION, Log, at
from tests.link.no_operations import no_long_work
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.link.test_status_record import FACTS
from tests.no_changes import NoChanges
from tests.owner_link.service_link import runner_without_acts
from tests.saved_jobs_kit import NoJobs
from tests.schedule_kit import NO_REPOS, job, utc
from tests.watch_kit import NoFindings

HELLO = LinkHelloParams(protocols=(1,), client=ClientInfo(name="test", version="0.1"))
# Every read of a message waits at most this long, so a lost one fails the
# test instead of hanging it.
WAIT_S = 5.0


@dataclass
class Bench:
    """A link whose feed runs, over a log and an inbox a test writes to."""

    wake: Wake = field(default_factory=Wake)
    inner: InMemoryEventLog = field(
        default_factory=lambda: InMemoryEventLog({}, 200_000)
    )
    inbox: InMemoryInbox = field(default_factory=lambda: InMemoryInbox(200_000))
    signals: SignalHub = field(default_factory=SignalHub)
    # Each session in a lane's line, with how many are ahead of it.
    ahead: dict[str, int] = field(default_factory=dict[str, int])
    # Your default mode, which a new chat starts in.
    default_mode: records.PermissionMode = "auto"
    # The run ledger, which names the job a job's session runs.
    jobs: InMemoryJobLedger = field(default_factory=InMemoryJobLedger)
    status: records.Status = field(
        default_factory=lambda: status_record(
            FACTS, reading=False, results_waiting=0, keep_here=False
        )
    )

    def __post_init__(self) -> None:
        self.log = NotifyingLog(self.inner, self.wake.wake)
        parts = FeedParts(
            log=self.log,
            wake=self.wake,
            clock=StillClock(),
            outside=_outside,
            service_now=_service_now,
            folded=lambda: self.signals.collections_changed(MOVED_BY_EVENTS),
        )
        self.feed = Feed(parts, 0)
        # The link's inbox tells the hub of each message that starts or
        # stops waiting. A test that writes to `inbox` itself does not.
        self.told = NotifyingInbox(self.inbox, self.signals.waiting_changed)
        context = LinkContext(
            log=self.log,
            status=self._status,
            inbox=self.told,
            feed=self.feed,
            signals=self.signals,
            ahead=lambda: self.ahead,
            **vars(outbox_parts(self.log)),
            settings=settings_parts(),
            default_mode=lambda: self.default_mode,
            marks=MARKS,
            attention=ATTENTION,
            operations=no_long_work(self.signals),
            own=OwnParts(
                [
                    JobsParts(
                        ledger=self.jobs,
                        saved=NoJobs(),
                        folder=Path("made-up-store"),
                        repos=NO_REPOS,
                        rollout=InMemoryRolloutLedger(),
                        changes=NoChanges(),
                        findings=NoFindings(),
                    )
                ]
            ),
        )
        facts = HelloFacts(
            role="service",
            code_revision="0a1b2c3",
            owner=lambda: OwnerFacts(zone=None, phone_paired=False),
            other_version="The service runs a different version of this program.",
        )
        self.service = LinkService(
            context, facts, ("link", "watch"), runner_without_acts(context)
        )

    async def connected(self) -> OwnerLink:
        connection = self.service.connect()
        assert not isinstance(await connection.hello(HELLO), Refusal)
        return connection

    async def save(self, *events: Event) -> None:
        await save_made(self.log, *events)

    async def _status(self) -> records.Status | Failure:
        return self.status

    async def save_unheard(self, *events: Event) -> None:
        """Save as another program would: the feed's flag is not raised."""
        await save_made(self.inner, *events)

    async def settled(self) -> None:
        """Let the feed read everything saved, as far as its flag says."""
        for _ in range(50):
            await asyncio.sleep(0)


# Each session whose fold was built from the log, in the order built.
BUILT: list[str] = []


async def _outside(session_id: str, own: Sequence[Event]) -> Outside:
    BUILT.append(session_id)
    return Outside()


async def _service_now() -> ServiceNow:
    return ServiceNow(
        safe=False,
        waiting=frozenset({SESSION}),
        carried=frozenset(),
        proofs=PROOFS_WITHOUT_A_KEY,
    )


def benched(
    test: Callable[..., Coroutine[Any, Any, None]],
) -> Callable[..., None]:
    """Run an async test given a bench whose link runs, then stop the link.

    pytest sees the test's other parameters, such as fixtures, and not
    the bench.
    """

    def run(*args: Any, **kwargs: Any) -> None:
        async def scene() -> None:
            made = Bench()
            running = asyncio.ensure_future(made.service.until_failed())
            try:
                await test(made, *args, **kwargs)
            finally:
                running.cancel()
                await asyncio.gather(running, return_exceptions=True)

        asyncio.run(scene())

    signature = inspect.signature(test)
    rest = list(signature.parameters.values())[1:]
    run.__signature__ = signature.replace(parameters=rest)  # type: ignore[attr-defined]
    run.__name__ = test.__name__
    return run


def opened(found: Watch | Refusal) -> Watch:
    assert isinstance(found, Watch), found
    return found


async def read(watch: Watch) -> StreamMessage | None:
    return await asyncio.wait_for(watch.stream.next(), WAIT_S)


async def read_to_caught_up(watch: Watch) -> list[records.WatchChangesParams]:
    found: list[records.WatchChangesParams] = []
    while not isinstance(message := await read(watch), records.WatchCaughtUpParams):
        assert isinstance(message, records.WatchChangesParams), message
        found.append(message)
    return found


def places(messages: Sequence[StreamMessage | None]) -> list[int]:
    return [m.pos for m in messages if isinstance(m, records.WatchChangesParams)]


def waiting_row(native_id: str, text: str = "Plan my week.") -> Inbound:
    return Inbound(
        channel="telegram",
        native_id=native_id,
        conversation=SESSION,
        sender=Sender(id="owner", verified=True),
        kind="message",
        text=text,
        sent_at="2026-12-01T09:00:00.000Z",
        received_at="2026-12-01T09:00:00.000Z",
    )


@benched
async def test_the_snapshot_holds_what_is_true_now(bench: Bench) -> None:
    log = Log()
    await bench.save(log.started())
    await bench.inbox.accept(waiting_row("n1"))
    answer = dataclasses.replace(
        waiting_row("n2"), kind="approval_answer", answer="yes", approval_id="q1"
    )
    await bench.inbox.accept(answer)
    watch = opened(await (await bench.connected()).watch(None))
    snapshot = watch.snapshot
    assert (snapshot.head_pos, snapshot.start_over) == (1, False)
    assert snapshot.status.state == "serving"
    assert (snapshot.questions, snapshot.attention) == ((), ())
    # Only the collections whose capability is built have a mark.
    assert set(snapshot.revs) == {
        "artifacts",
        "attention",
        "comments",
        "deleted",
        "connectors",
        "copies",
        "disk_folders",
        "downloads",
        "experiments",
        "folders",
        "improvement",
        "job_runs",
        "jobs",
        "memory",
        "model_tests",
        "models",
        "operations",
        "page_layouts",
        "phone",
        "secrets",
        "settings",
        "sites",
        "skills",
    }
    # A typed answer is not a waiting message.
    [waiting] = snapshot.waiting
    assert waiting.message.text.text == "Plan my week."
    # The message waits for a session that has started: it is shown with
    # that session as it is, which began when its first event was saved.
    assert (waiting.session.began_on, waiting.session.started_at) == ("phone", at(1))
    assert waiting.session.state == "waiting"
    assert await read(watch) == records.WatchCaughtUpParams(pos=1)


@benched
async def test_a_waiting_message_s_new_session_shows_the_mode_it_will_start_in(
    bench: Bench,
) -> None:
    bench.default_mode = "ask"
    parent = Log(session="p" * 64)
    await bench.save(parent.started(mode="auto"), parent.mode("read_only", "auto"))
    origin = SubRunOrigin(parent.session, "run-1", 3, "read_pages", 1)
    claimed = read_only_job_claimed()
    assert await bench.jobs.record_tick([claimed], {}, ()) is None
    assert claimed.session_id is not None
    rows = {
        "chat": waiting_row("n1"),
        "job": dataclasses.replace(
            waiting_row("n2"), channel=JOBS_CHANNEL, conversation=claimed.session_id
        ),
        "helper": dataclasses.replace(
            waiting_row("n3"), conversation="h" * 64, sub_run=origin
        ),
    }
    for row in rows.values():
        await bench.inbox.accept(row)
    watch = opened(await (await bench.connected()).watch(None))
    shown = {each.session.id: each.session.mode for each in watch.snapshot.waiting}
    # A chat in your default, a job in its job's own, a helper in its
    # parent's mode.
    assert shown == {
        SESSION: "ask",
        claimed.session_id: "read_only",
        "h" * 64: "read_only",
    }


@benched
async def test_a_follow_up_that_waits_is_no_waiting_message(bench: Bench) -> None:
    row = dataclasses.replace(
        waiting_row("n1"), channel=JOBS_CHANNEL, follow_up=FollowUp((7,))
    )
    assert not isinstance(await bench.inbox.accept(row), Failure)
    await bench.inbox.accept(waiting_row("n2", "And the dentist."))
    watch = opened(await (await bench.connected()).watch(None))
    said = [each.message.text.text for each in watch.snapshot.waiting]
    assert said == ["And the dentist."]


def read_only_job_claimed() -> OccurrenceRow:
    """The run ledger's row of a job whose mode is read only, its run started."""
    found = dataclasses.replace(
        job("notes", every_minutes=60), permission_mode="read_only"
    )
    now = utc("2026-12-01 09:00")
    return facts_of(found, {}, now).claimed(now, "on_time")


@benched
async def test_an_open_question_is_in_the_snapshot_with_the_proofs_it_takes(
    bench: Bench,
) -> None:
    log = Log()
    call = ToolCallPart(id="call-1", name="put", arguments={"path": "notes.md"})
    await bench.save(log.started(), log.run(), log.asked_model(), log.replied(call))
    await bench.save(log.question(reply_seq=4, code_reason="cannot_undo"))
    watch = opened(await (await bench.connected()).watch(None))
    [question] = watch.snapshot.questions
    assert (question.level, question.ending) == ("strong", None)
    assert question.accepts == PROOFS_WITHOUT_A_KEY


@benched
async def test_an_open_question_needs_you_until_it_is_answered(bench: Bench) -> None:
    log = Log()
    call = ToolCallPart(id="call-1", name="put", arguments={"path": "notes.md"})
    await bench.save(log.started(), log.run(), log.asked_model(), log.replied(call))
    await bench.save(log.question(reply_seq=4))
    # The list reads each session as the feed has folded it.
    await bench.settled()
    connection = await bench.connected()
    watch = opened(await connection.watch(None))
    [asked] = watch.snapshot.attention
    assert (asked.id, asked.kind, asked.question) == ("question:q1", "question", "q1")
    assert (asked.session, asked.run, asked.line.text) == (
        SESSION,
        "run-1",
        "put asks for your yes.",
    )
    listed = await connection.read("attention.list", {})
    assert isinstance(listed, dict), listed
    assert listed["rev"] == watch.snapshot.revs["attention"]
    await bench.save(log.in_run(APPROVAL_ANSWERED, ANSWER))
    signal = await heard_collection(watch, "attention")
    after = await connection.read("attention.list", {})
    assert isinstance(after, dict), after
    assert (after["entries"], after["rev"]) == ([], signal.rev)


async def heard_collection(watch: Watch, name: str) -> records.CollectionSignal:
    # Messages of other kinds pass by; each read is bounded.
    while True:
        message = await read(watch)
        assert message is not None, "the stream ended"
        if (
            isinstance(message, records.WatchSignalParams)
            and isinstance(message.signal, records.CollectionSignal)
            and message.signal.name == name
        ):
            return message.signal


ANSWER: JsonObject = {
    "approval_id": "q1",
    "answer": "yes",
    "answered_by": "you",
    "channel": "telegram",
    "unexpected": False,
    "proof": None,
}


@benched
async def test_a_watch_from_now_hears_each_change_saved_after_it(bench: Bench) -> None:
    log = Log()
    await bench.save(log.started())
    await bench.settled()
    watch = opened(await (await bench.connected()).watch(None))
    assert await read(watch) == records.WatchCaughtUpParams(pos=1)
    await bench.save(log.mode("ask", None), log.mode("auto", "ask"))
    assert places([await read(watch), await read(watch)]) == [2, 3]


@benched
async def test_a_watch_behind_the_feed_catches_up_then_joins_it(bench: Bench) -> None:
    log = Log()
    await bench.save(log.started(), log.mode("ask", None), log.asked_model())
    await bench.settled()
    assert bench.feed.place == 3
    watch = opened(await (await bench.connected()).watch(0))
    # The model's request changes nothing a client holds.
    assert places(await read_to_caught_up(watch)) == [1, 2]
    await bench.save(log.mode("auto", "ask"))
    assert places([await read(watch)]) == [4]


@benched
async def test_a_watch_ahead_of_the_feed_drops_what_the_feed_sends_late(
    bench: Bench,
) -> None:
    log = Log()
    await bench.save(log.started())
    await bench.settled()
    # Saved where the feed is not told, so the feed is behind the log.
    await bench.save_unheard(log.mode("ask", None))
    assert bench.feed.place == 1
    watch = opened(await (await bench.connected()).watch(None))
    assert watch.snapshot.head_pos == 2
    assert await read(watch) == records.WatchCaughtUpParams(pos=2)
    await bench.save(log.mode("auto", "ask"))
    # The feed sends 2 and 3; the watch already holds 2 from its snapshot.
    assert places([await read(watch)]) == [3]


@benched
async def test_a_place_beyond_the_newest_starts_over_from_the_newest(
    bench: Bench,
) -> None:
    log = Log()
    await bench.save(log.started())
    watch = opened(await (await bench.connected()).watch(9))
    assert (watch.snapshot.head_pos, watch.snapshot.start_over) == (1, True)
    assert await read(watch) == records.WatchCaughtUpParams(pos=1)


@benched
async def test_a_second_watch_is_refused_and_one_closed_can_be_opened_again(
    bench: Bench,
) -> None:
    connection = await bench.connected()
    first = opened(await connection.watch(None))
    again = await connection.watch(None)
    assert isinstance(again, Refusal) and again.reason == "already_watching"
    await read(first)
    assert (bench.feed.listeners, bench.signals.listeners) == (1, 1)
    assert await connection.read("watch.close", {}) == {}
    assert await read(first) is None
    assert (bench.feed.listeners, bench.signals.listeners) == (0, 0)
    assert isinstance(await connection.watch(None), Watch)


@benched
async def test_a_client_too_slow_to_keep_up_has_its_watch_ended(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(stream_module, "WATCH_QUEUE", 3)
    log = Log()
    await bench.save(log.started())
    await bench.settled()
    connection = await bench.connected()
    watch = opened(await connection.watch(None))
    modes = ["ask", "auto", "ask", "auto"]
    await bench.save(*(log.mode(to, None) for to in modes))
    await bench.settled()
    # The caught-up message and two changes fill the queue of three; the
    # third change ends the stream, which then gives nothing more.
    assert await read(watch) is None
    assert (bench.feed.listeners, bench.signals.listeners) == (0, 0)
    # The connection's watch has ended, so a new one may open on it.
    assert isinstance(await connection.watch(None), Watch)


@benched
async def test_a_watch_that_meets_a_failed_store_as_it_catches_up_ends_the_service(
    bench: Bench,
) -> None:
    log = Log()
    await bench.save(log.started(), log.mode("ask", None))
    await bench.settled()
    failure = Failure(kind="fatal", effect="none", message="made-up", source="test")

    tail = bench.inner.tail

    async def failing_tail(after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        # Only the watch reads from the start: the feed is past it.
        return failure if after_pos == 0 else await tail(after_pos, limit)

    connection = await bench.connected()
    bench.inner.tail = failing_tail  # type: ignore[method-assign]
    watch = opened(await connection.watch(0))
    assert await read(watch) is None
    assert await asyncio.wait_for(bench.service.until_failed(), WAIT_S) == failure
    assert bench.feed.listeners == 0


@pytest.mark.parametrize("seed", range(20))
@benched
async def test_a_watch_closed_at_any_place_and_opened_again_misses_nothing(
    bench: Bench, seed: int
) -> None:
    # Made-up runs of two sessions: changes saved before the first watch
    # and while the watches go on. Each watch is closed at a place chosen
    # at random, and the next opens from it.
    choose = random.Random(seed)
    logs = [Log(), Log(session="o" * 64)]
    for made in logs:
        await bench.save(made.started())
    for _ in range(choose.randint(0, 30)):
        await bench.save(_some_event(choose, logs))
    await bench.settled()
    later = [_some_event(choose, logs) for _ in range(choose.randint(0, 30))]
    heard: list[records.WatchChangesParams] = []
    place = 0
    connection = await bench.connected()
    while True:
        watch = opened(await connection.watch(place))
        caught_up = await _read_some(watch, choose, heard, later, bench)
        if heard:
            place = heard[-1].pos
        assert await connection.read("watch.close", {}) == {}
        if caught_up is not None and not later:
            # A change saved just before the watch caught up may still be
            # ahead of where it caught up: the next watch reads it.
            if caught_up == await bench.log.head():
                break
        elif caught_up is not None:
            await bench.save(later.pop(0))
    whole = opened(await (await bench.connected()).watch(0))
    assert heard == await read_to_caught_up(whole)
    assert places(heard) == sorted(set(places(heard)))


async def _read_some(
    watch: Watch,
    choose: random.Random,
    heard: list[records.WatchChangesParams],
    later: list[Event],
    bench: Bench,
) -> int | None:
    # Reads a few messages, saving some of the later events between them,
    # and gives where the watch caught up, if it did before the client
    # stopped.
    for _ in range(choose.randint(1, 5)):
        message = await read(watch)
        if isinstance(message, records.WatchCaughtUpParams):
            return message.pos
        assert isinstance(message, records.WatchChangesParams), message
        heard.append(message)
        if later and choose.random() < 0.5:
            await bench.save(later.pop(0))
    return None


def _some_event(choose: random.Random, logs: list[Log]) -> Event:
    made = choose.choice(logs)
    match choose.randrange(3):
        case 0:
            return made.mode(choose.choice(["ask", "auto", "read_only"]), None)
        case 1:
            return made.message(f"Made-up message {choose.randrange(1000)}.")
        case _:
            return made.asked_model()


@benched
async def test_a_watch_catching_up_keeps_its_folds_from_batch_to_batch(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(stream_module, "BATCH", 2)
    log = Log()
    await bench.save(log.started(), *(log.mode("ask", None) for _ in range(6)))
    await bench.settled()
    BUILT.clear()
    watch = opened(await (await bench.connected()).watch(0))
    assert places(await read_to_caught_up(watch)) == list(range(1, 8))
    # Built once, at its first event, though the catch-up read four batches.
    assert BUILT == [SESSION]


@benched
async def test_a_client_far_behind_is_waited_for_while_its_watch_catches_up(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(stream_module, "WATCH_QUEUE", 3)
    log = Log()
    await bench.save(log.started(), *(log.mode("ask", None) for _ in range(9)))
    await bench.settled()
    watch = opened(await (await bench.connected()).watch(0))
    await bench.settled()
    # Ten changes behind, more than the queue holds: none is lost.
    assert places(await read_to_caught_up(watch)) == list(range(1, 11))


@benched
async def test_a_watch_closed_while_it_catches_up_stops_reading(bench: Bench) -> None:
    log = Log()
    await bench.save(log.started(), log.mode("ask", None))
    await bench.settled()
    tail = bench.inner.tail
    held = asyncio.Event()
    reading = asyncio.Event()

    async def held_tail(after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        # Only the watch reads from the start: the feed is past it.
        if after_pos == 0:
            reading.set()
            await held.wait()
        return await tail(after_pos, limit)

    bench.inner.tail = held_tail  # type: ignore[method-assign]
    connection = await bench.connected()
    watch = opened(await connection.watch(0))
    await asyncio.wait_for(reading.wait(), WAIT_S)
    assert await connection.read("watch.close", {}) == {}
    held.set()
    await bench.settled()
    assert await read(watch) is None
    assert bench.feed.listeners == 0
    # Nothing failed: the link still runs.
    assert isinstance(await connection.watch(None), Watch)


@benched
async def test_a_catch_up_that_fills_the_queue_still_says_it_caught_up(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(stream_module, "WATCH_QUEUE", 3)
    log = Log()
    await bench.save(log.started(), log.mode("ask", None), log.mode("auto", "ask"))
    await bench.settled()
    watch = opened(await (await bench.connected()).watch(0))
    # Three changes fill the queue before the client reads any.
    await bench.settled()
    assert places(await read_to_caught_up(watch)) == [1, 2, 3]


async def read_signal(watch: Watch) -> records.Signal:
    message = await read(watch)
    assert isinstance(message, records.WatchSignalParams), message
    return message.signal


@benched
async def test_a_message_that_starts_to_wait_is_signalled_with_the_whole_set(
    bench: Bench,
) -> None:
    await bench.save(Log().started())
    watch = opened(await (await bench.connected()).watch(None))
    assert await read(watch) == records.WatchCaughtUpParams(pos=1)
    await bench.told.accept(waiting_row("n1"))
    first = await read_signal(watch)
    await bench.told.accept(waiting_row("n2", "And the dentist."))
    second = await read_signal(watch)
    assert isinstance(first, records.WaitingSignal)
    assert isinstance(second, records.WaitingSignal)
    texts = [found.message.text.text for found in second.messages]
    assert texts == ["Plan my week.", "And the dentist."]
    assert second.messages[:1] == first.messages
    # The message waits for the session that has started.
    assert first.messages[0].session.state == "waiting"


@benched
async def test_a_lane_s_line_moving_is_signalled_by_session(bench: Bench) -> None:
    watch = opened(await (await bench.connected()).watch(None))
    assert await read(watch) == records.WatchCaughtUpParams(pos=0)
    bench.ahead.update({"sess-a": 0, "sess-b": 1})
    bench.signals.queue_changed()
    assert await read_signal(watch) == records.QueueSignal(session="sess-a", ahead=0)
    assert await read_signal(watch) == records.QueueSignal(session="sess-b", ahead=1)


@benched
async def test_a_change_of_state_while_a_watch_catches_up_comes_once_it_joins(
    bench: Bench,
) -> None:
    await bench.save(Log().started())
    await bench.settled()
    tail = bench.inner.tail
    held = asyncio.Event()

    async def held_tail(after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        # Only the watch reads from the start: the feed is past it.
        if after_pos == 0:
            await held.wait()
        return await tail(after_pos, limit)

    bench.inner.tail = held_tail  # type: ignore[method-assign]
    watch = opened(await (await bench.connected()).watch(0))
    # The status changes, and is signalled, while the watch reads.
    bench.status = dataclasses.replace(bench.status, results_waiting=1)
    bench.signals.status_changed()
    await bench.settled()
    held.set()
    assert places(await read_to_caught_up(watch)) == [1]
    assert await read_signal(watch) == records.StatusSignal(status=bench.status)


@benched
async def test_a_client_too_slow_for_its_signals_is_told_some_were_dropped(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(stream_module, "WATCH_QUEUE", 3)
    watch = opened(await (await bench.connected()).watch(None))
    await bench.settled()
    # The caught-up message and two signals fill the queue of three. The
    # next two signals are dropped, and the stream goes on.
    for count in (1, 2, 3, 4):
        bench.ahead["sess-a"] = count
        bench.signals.queue_changed()
        await bench.settled()
    found: list[StreamMessage | None] = []
    for _ in range(5):
        found.append(await read(watch))
        await bench.settled()
    # Once the client has read all it was behind on, it is told signals
    # were dropped, once, and then given the place in line it did not hear.
    assert found == [
        records.WatchCaughtUpParams(pos=0),
        records.WatchSignalParams(
            signal=records.QueueSignal(session="sess-a", ahead=1)
        ),
        records.WatchSignalParams(
            signal=records.QueueSignal(session="sess-a", ahead=2)
        ),
        records.WatchSignalParams(signal=records.DroppedSignal()),
        records.WatchSignalParams(
            signal=records.QueueSignal(session="sess-a", ahead=4)
        ),
    ]
    bench.ahead["sess-a"] = 5
    bench.signals.queue_changed()
    assert await read_signal(watch) == records.QueueSignal(session="sess-a", ahead=5)
