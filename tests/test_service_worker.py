"""The service's worker: one session at a time, chats first, questions parked."""

import asyncio
import dataclasses
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from typing import cast
from zoneinfo import ZoneInfo

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.adapters.made_up_world import MadeUpWorld, WorldTools
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.core.coding_start import (
    NO_CODE_SETTINGS,
    CodingParts,
    CopyParts,
    NoCoding,
)
from lamplighter.core.event_types import (
    CHAT_MODEL_SET,
    CHAT_SENT_OUT,
    READ_VERSION,
    ROUTE_DECIDED,
    SESSION_STARTED,
    USER_MESSAGE,
)
from lamplighter.core.from_step import FromStep, from_step_inbound, from_step_key
from lamplighter.core.handed_call import handed_spec
from lamplighter.core.job_kept import row_kept_here
from lamplighter.core.job_runs import job_inbound, job_of
from lamplighter.core.job_sessions import JobSessions
from lamplighter.core.occurrence_facts import REHEARSAL_KEY_END
from lamplighter.core.open_questions import OpenQuestions
from lamplighter.core.rehearsals import owner_rehearsal_inbound, shadow_inbound
from lamplighter.core.reply_places import ReplyPlaces
from lamplighter.core.right_of_way import RightOfWay
from lamplighter.core.run_configs import TurnParts
from lamplighter.core.run_spec import NamedModel, RunSpec
from lamplighter.core.sender import Sender, SenderParts
from lamplighter.core.session_lanes import (
    BACKGROUND_LANE,
    CHAT_LANE,
    Lane,
    SessionLanes,
)
from lamplighter.core.user_message import user_message_payload
from lamplighter.core.worker import Worker, WorkerParts
from lamplighter.core.worker_queue import ReadySessions
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    ApprovalAsk,
    Capabilities,
    Channel,
    Clock,
    DeliveryReceipt,
    Event,
    Failure,
    Inbound,
    InboxEntry,
    JsonObject,
    NewEvent,
    OccurrenceRow,
    Outbound,
    TextPart,
    ToolCallPart,
    inbound_event_id,
    job_session_id,
    rehearsal_session_id,
    shadow_session_id,
    side_log_id,
    utc_text,
)
from tests.ladder_kit import on_this_mac
from tests.loop_kit import Loop, in_memory, in_order, note_tools
from tests.model_by_request import ModelByRequest
from tests.question_kit import (
    ASK_PUT,
    DONE,
    USAGE,
    Joined,
    Scene,
    asks,
    put,
    scene_of,
    send,
    with_rules,
)
from tests.rollout_kit import SECOND as CANDIDATE
from tests.run_history import CLAIMS_CHECK, MODEL_NAME, SPEC, inbound
from tests.test_job_runs import SESSION as JOB_SESSION
from tests.test_job_runs import row_of as job_row
from tests.test_keep_here import HERE
from tests.waiting_clock import JumpingClock, settle

PHONE = Capabilities(buttons=True, edits=True)
SCREEN = Capabilities(buttons=False, edits=False)
# A made-up channel the service pushes to, besides the phone.
SCREEN_CHANNEL = "screen"
UTC = ZoneInfo("UTC")
KEPT_DONE = ScriptedReply((TextPart(text="Done, privately."),), "end", USAGE)
MOST_TURNS = 200_000
# A run a kill left open, as `run_started` saves it.
OPEN_RUN = {
    "kept_here": False,
    "check": CLAIMS_CHECK,
    "trigger": "message",
    "attempt": 0,
}


@dataclass
class Screen:
    """A channel that shows each message and each progress line it is given."""

    capabilities: Capabilities
    clock: Clock | None = None
    sent: list[Outbound] = field(default_factory=lambda: [])
    sent_at: list[float] = field(default_factory=lambda: [])
    progress: list[tuple[str, str]] = field(default_factory=lambda: [])

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        self.sent.append(out)
        if self.clock is not None:
            self.sent_at.append(self.clock.monotonic())
        return DeliveryReceipt(at="2026-11-26T07:35:12.345Z")

    def receive(self) -> AsyncGenerator[Inbound]:
        return _nothing()

    async def ack(self, native_id: str) -> None:
        del native_id

    async def show_progress(self, run_id: str, text: str) -> None:
        self.progress.append((run_id, text))


async def _nothing() -> AsyncGenerator[Inbound]:
    return
    yield


@dataclass
class Service:
    """Workers and a sender on one loop's ports, with one channel of each kind."""

    loop: Loop
    phone: Screen = field(default_factory=lambda: Screen(PHONE))
    screen: Screen = field(default_factory=lambda: Screen(SCREEN))
    specs: list[bool] = field(default_factory=lambda: [])
    spec: RunSpec = SPEC
    coding: CodingParts | NoCoding = NoCoding(NO_CODE_SETTINGS)
    copies: CopyParts | None = None
    # One worker for each lane, each with its own queue. The first is
    # `worker`, with `ready`: the coding tests ask for the coding lane's.
    lanes: tuple[Lane, ...] = (CHAT_LANE,)
    # Whether you have all work but the chats paused.
    paused: bool = False

    def __post_init__(self) -> None:
        self.readies = [ReadySessions() for _ in self.lanes]
        self.ready = self.readies[0]
        self.questions = OpenQuestions()
        self.ledger = InMemoryJobLedger()
        self.settled: list[OccurrenceRow] = []
        self.job_specs: list[tuple[OccurrenceRow, bool]] = []
        self.rehearsed: list[OccurrenceRow] = []
        # The rows of the rehearsals you asked for, while their jobs are in force.
        self.yours: dict[str, OccurrenceRow] = {}
        # Whether a rehearsal still has a candidate in shadow to run on.
        self.in_shadow = True
        jobs = JobSessions(self.ledger)
        channels = ReplyPlaces(self.loop.log, jobs)
        self.sender = Sender(
            SenderParts(
                self.loop.outbox, self.loop.log, self.loop.clock, channels, self.pick
            )
        )
        self.phone.clock = self.loop.clock
        # A kept run gets its own parts: here, a model with its own words.
        kept_model = ModelByRequest(in_order(*[KEPT_DONE] * 10))
        self.kept_deps = dataclasses.replace(
            self.loop.deps, models={MODEL_NAME: kept_model}
        )
        self._yielding_inbox()
        self.deps = self.loop.deps
        self.session_lanes = SessionLanes(self.loop.log, jobs)
        way = RightOfWay(self.wake_workers, lambda: self.paused)
        self.way = way
        self.workers = [
            Worker(
                WorkerParts(
                    deps=self.deps,
                    run_parts=self.run_parts,
                    handed_parts=self.handed_parts,
                    rehearsal_parts=self.rehearsal_parts,
                    rehearsal_row=self.rehearsal_row,
                    jobs=jobs,
                    settled=self.settle,
                    ready=ready,
                    questions=self.questions,
                    channels=channels,
                    sender=self.sender,
                    pick=self.pick,
                    zone=lambda: UTC,
                    coding=self.coding,
                    lane=lane,
                    lanes=self.session_lanes,
                    way=way,
                )
            )
            for lane, ready in zip(self.lanes, self.readies, strict=True)
        ]
        self.worker = self.workers[0]

    async def rehearsal_row(self, key: str) -> OccurrenceRow | None:
        return self.yours.get(key)

    def wake_workers(self) -> None:
        for worker in self.workers:
            worker.wake.wake()

    def worker_lanes(self) -> WorkerLanes:
        by_lane = dict(zip(self.lanes, self.workers, strict=True))
        return WorkerLanes(by_lane, self.session_lanes)

    async def run_parts(
        self, events: Sequence[Event], job: OccurrenceRow | None, kept_here: bool
    ) -> TurnParts | Failure:
        # One config only: the spec and parts the worker's own tests need.
        del events
        spec = (
            self.spec_for(kept_here) if job is None else self.job_spec(job, kept_here)
        )
        deps = self.kept_deps if kept_here else self.deps
        return TurnParts(spec, deps, self.copies)

    async def handed_parts(
        self, events: Sequence[Event], kept_here: bool
    ) -> TurnParts | Failure:
        turn = await self.run_parts(events, None, kept_here)
        assert not isinstance(turn, Failure)
        return dataclasses.replace(turn, spec=handed_spec(turn.spec, ()))

    async def rehearsal_parts(
        self, events: Sequence[Event], row: OccurrenceRow
    ) -> TurnParts | None:
        del events
        self.rehearsed.append(row)
        if not self.in_shadow:
            return None
        spec = self.kept_or_not(self.spec, job_of(row).kept_here)
        return TurnParts(dataclasses.replace(spec, kind="shadow"), self.deps, None)

    def job_spec(self, row: OccurrenceRow, kept_here: bool) -> RunSpec:
        self.job_specs.append((row, kept_here))
        return self.kept_or_not(self.spec, kept_here)

    async def settle(self, row: OccurrenceRow) -> Failure | None:
        self.settled.append(row)
        return None

    def _yielding_inbox(self) -> None:
        # Each read of the inbox gives the other tasks a turn, as a store on
        # a drive does, so a worker that never waits still lets a test look.
        read = self.loop.inbox.pending

        async def pending() -> tuple[InboxEntry, ...] | Failure:
            await asyncio.sleep(0)
            return await read()

        self.loop.inbox.pending = pending  # type: ignore[method-assign]  # see above

    def pick(self, channel: str, session_id: str) -> Channel | None:
        del session_id
        return self.phone if channel == "telegram" else self.screen

    def spec_for(self, kept_here: bool) -> RunSpec:
        self.specs.append(kept_here)
        return self.kept_or_not(self.spec, kept_here)

    def kept_or_not(self, spec: RunSpec, kept_here: bool) -> RunSpec:
        # Only a model on this Mac answers a run that is kept here.
        if not kept_here:
            return spec
        models = tuple(
            dataclasses.replace(
                each, profile=dataclasses.replace(each.profile, stays_on_mac=True)
            )
            for each in spec.models
        )
        return dataclasses.replace(spec, models=models, kept_here=True)

    async def say(self, *messages: Inbound) -> None:
        for message in messages:
            accepted = await self.loop.inbox.accept(message)
            assert not isinstance(accepted, Failure), accepted

    async def work_until(self, done: Callable[[], bool], most_s: float = 600) -> None:
        """Run the workers and the sender until `done`, or for `most_s` on the clock.

        A worker that loops without letting the clock move is stopped after
        a bound on turns of the event loop, and the test then fails.
        """
        tasks = [
            *(asyncio.ensure_future(run()) for run in self._runs()),
            asyncio.ensure_future(self.sender.run()),
        ]
        clock = self.loop.clock
        started = clock.monotonic()
        turns = 0
        while not done() and clock.monotonic() - started < most_s:
            for task in tasks:
                assert not task.done(), task.result()
            turns += 1
            assert turns < MOST_TURNS, "the worker went round with the clock still"
            await asyncio.sleep(0)
        for task in tasks:
            task.cancel()
        await asyncio.wait(tasks)
        await settle()

    def _runs(self) -> list[Callable[[], Awaitable[Failure]]]:
        # As the service runs them: background work waits for the chat
        # lane's undos, where there is a chat lane.
        lanes = self.worker_lanes()
        return [
            partial(lanes.run_after_undos, lane)
            if lane == BACKGROUND_LANE and CHAT_LANE in self.lanes
            else worker.run
            for lane, worker in lanes.by_lane.items()
        ]

    async def events(self, session_id: str) -> tuple[Event, ...]:
        return await self.loop.events(session_id)


def chat(native_id: str, session_id: str, channel: str, at: str) -> Inbound:
    return dataclasses.replace(
        inbound(native_id, session=session_id),
        channel=channel,
        sent_at=at,
        received_at=at,
    )


AT_1 = "2026-11-26T07:30:00.000Z"
AT_2 = "2026-11-26T07:31:00.000Z"
AT_3 = "2026-11-26T07:32:00.000Z"


def service(*lanes: Lane) -> Service:
    """Give a service whose model says it is done, with these lanes or the chat's."""
    clock = JumpingClock()
    loop = in_memory(ModelByRequest(in_order(*[DONE] * 10)), clock)
    return Service(loop, lanes=lanes or (CHAT_LANE,))


def run_order(events_by_session: dict[str, tuple[Event, ...]]) -> list[str]:
    starts = [
        (event.pos, session_id)
        for session_id, events in events_by_session.items()
        for event in events
        if event.type == RUN_STARTED
    ]
    return [session_id for _, session_id in sorted(starts)]


def test_chats_are_carried_on_before_other_sessions_each_oldest_first() -> None:
    made = service()

    async def scenario() -> list[str]:
        await made.say(
            chat("n1", "sess-other", "elsewhere", AT_1),
            chat("n2", "sess-late-chat", "telegram", AT_3),
            chat("n3", "sess-early-chat", "terminal", AT_2),
        )
        # The terminal's reply is shown on the Mac, so only the others are sent.
        await made.work_until(
            lambda: len(made.phone.sent) == 1 and len(made.screen.sent) == 1
        )
        return run_order(
            {
                sid: await made.events(sid)
                for sid in ("sess-other", "sess-late-chat", "sess-early-chat")
            }
        )

    assert asyncio.run(scenario()) == [
        "sess-early-chat",
        "sess-late-chat",
        "sess-other",
    ]
    assert [out.text for out in made.phone.sent] == ["Done."]


def test_a_message_saved_while_the_worker_runs_is_taken_up_when_it_is_woken() -> None:
    made = service()

    async def scenario() -> None:
        task = asyncio.ensure_future(made.worker.run())
        sender = asyncio.ensure_future(made.sender.run())
        await settle()
        assert made.phone.sent == []
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        made.worker.wake.wake()
        while not made.phone.sent:
            await asyncio.sleep(0)
        task.cancel()
        sender.cancel()
        await asyncio.wait([task, sender])

    asyncio.run(scenario())
    assert [out.text for out in made.phone.sent] == ["Done."]
    # The worker wakes the sender, so the reply does not wait for its round.
    assert made.phone.sent_at == [0.0]
    assert made.ready.working is None
    assert not made.ready.is_ready("sess-a")


def test_a_message_kept_here_runs_its_session_with_the_parts_for_it() -> None:
    made = service()

    async def scenario() -> None:
        kept_here = dataclasses.replace(
            chat("n1", "sess-a", SCREEN_CHANNEL, AT_1), kept_here=True
        )
        await made.say(kept_here, chat("n2", "sess-b", SCREEN_CHANNEL, AT_2))
        await made.work_until(lambda: len(made.screen.sent) == 2)

    asyncio.run(scenario())
    assert made.specs == [True, False]
    assert [out.text for out in made.screen.sent] == [
        "Done, privately.",
        "Done.",
    ]


def test_a_chat_is_answered_here_until_you_say_to_send_it_out() -> None:
    made = service()

    async def answered(native_id: str, replies: int, kept: bool = False) -> None:
        line = chat(native_id, "sess-a", SCREEN_CHANNEL, AT_1)
        await made.say(dataclasses.replace(line, kept_here=kept))
        await made.work_until(lambda: len(made.screen.sent) == replies)

    async def send_out() -> None:
        payload: JsonObject = {"session": "sess-a", "client": "Made-up"}
        event = NewEvent(CHAT_SENT_OUT, READ_VERSION[CHAT_SENT_OUT], payload, AT_2)
        saved = await made.loop.log.append(side_log_id("sess-a"), [event], 0)
        assert not isinstance(saved, Failure), saved

    async def scenario() -> None:
        # The made-up spec says of no run that it was kept, so each line does.
        await answered("n1", 1)
        await answered("n2", 2, kept=True)
        await send_out()
        await answered("n3", 3)

    asyncio.run(scenario())
    assert made.specs == [False, True, False]
    assert [out.text for out in made.screen.sent] == [
        "Done.",
        "Done, privately.",
        "Done.",
    ]


def test_a_new_run_that_starts_on_a_model_here_is_kept_here() -> None:
    made = Service(in_memory(ModelByRequest(in_order(DONE))), spec=HERE)

    async def scenario() -> tuple[Event, ...]:
        # Nothing of the message says so: the worker works it out.
        await made.say(chat("n1", "sess-a", SCREEN_CHANNEL, AT_1))
        await made.work_until(lambda: len(made.screen.sent) == 1)
        return await made.events("sess-a")

    events = asyncio.run(scenario())
    assert made.screen.sent[0].text == "Done, privately."
    (started,) = [each for each in events if each.type == RUN_STARTED]
    assert started.payload["kept_here"] is True


def test_a_message_kept_here_never_joins_a_run_that_is_not() -> None:
    # The run waits for you when the line comes in.
    scene = scene_of(asks(send("news")))
    made = Service(scene.loop)

    async def scenario() -> tuple[Event, ...]:
        await made.say(chat("n1", "sess-a", SCREEN_CHANNEL, AT_1))
        await made.work_until(lambda: bool(made.ready.parked))
        line = chat("n2", "sess-a", SCREEN_CHANNEL, AT_2)
        await made.say(dataclasses.replace(line, kept_here=True))
        await made.work_until(lambda: False, most_s=30)
        return await made.events("sess-a")

    events = asyncio.run(scenario())
    first = next(each.run_id for each in events if each.type == RUN_STARTED)
    said = [each.run_id for each in events if each.type == USER_MESSAGE]
    assert said[0] == first and said[1:] != [first]
    # Waiting for that run to end, the worker does not ask for it over and over.
    assert len(made.specs) < 10


def test_the_model_you_set_for_a_chat_answers_its_next_run_and_no_other_s() -> None:
    made = service()
    two = NamedModel("other", SPEC.models[0].profile, SPEC.models[0].prices)
    made.spec = dataclasses.replace(SPEC, models=(*SPEC.models, two))
    client = made.deps.models[MODEL_NAME]
    made.deps = dataclasses.replace(
        made.deps, models={MODEL_NAME: client, "other": client}
    )

    async def scenario() -> list[object]:
        await made.say(chat("n1", "sess-a", SCREEN_CHANNEL, AT_1))
        await made.work_until(lambda: len(made.screen.sent) == 1)
        payload: JsonObject = {"session": "sess-a", "to": "other", "client": "Made-up"}
        event = NewEvent(CHAT_MODEL_SET, READ_VERSION[CHAT_MODEL_SET], payload, AT_2)
        saved = await made.loop.log.append(side_log_id("sess-a"), [event], 0)
        assert not isinstance(saved, Failure), saved
        await made.say(
            chat("n2", "sess-a", SCREEN_CHANNEL, AT_2),
            chat("n3", "sess-b", SCREEN_CHANNEL, AT_3),
        )
        await made.work_until(lambda: len(made.screen.sent) == 3)
        return [
            event.payload["model"]
            for session in ("sess-a", "sess-b")
            for event in await made.events(session)
            if event.type == ROUTE_DECIDED
        ]

    assert asyncio.run(scenario()) == [MODEL_NAME, "other", MODEL_NAME]


def test_an_open_run_left_by_a_kill_is_made_ready_at_the_start() -> None:
    made = service()

    async def scenario() -> None:
        at = utc_text(made.loop.clock.now())
        started = NewEvent(
            SESSION_STARTED,
            READ_VERSION[SESSION_STARTED],
            {"channel": "terminal", "mode": None},
            at,
        )
        cut_off = NewEvent(
            RUN_STARTED, READ_VERSION[RUN_STARTED], OPEN_RUN, at, run_id="r1"
        )
        saved = await made.loop.log.append("sess-a", (started, cut_off), 0)
        assert not isinstance(saved, Failure), saved
        assert await made.worker.mark_unfinished() is None

    asyncio.run(scenario())
    assert made.ready.is_ready("sess-a")
    assert not made.ready.is_ready("sess-b")


def test_a_store_failure_ends_the_worker_with_it() -> None:
    made = service()
    broken = Failure(kind="unavailable", effect="none", message="Made-up.", source="t")

    async def pending() -> Failure:
        return broken

    made.loop.inbox.pending = pending  # type: ignore[method-assign]  # a store that fails

    async def scenario() -> Failure:
        # Ends at once in real time, or the worker kept going past the failure.
        return await asyncio.wait_for(made.worker.run(), timeout=5)

    assert asyncio.run(scenario()) == broken


def test_a_session_with_nothing_to_do_is_no_longer_ready_and_the_next_goes() -> None:
    made = service()

    async def scenario() -> None:
        # Marked ready, as at a start, with no message and no run.
        made.ready.mark_ready("sess-a", AT_1)
        await made.say(chat("n1", "sess-b", "elsewhere", "2026-11-26T09:00:00.000Z"))
        await made.work_until(lambda: bool(made.screen.sent))

    asyncio.run(scenario())
    assert not made.ready.is_ready("sess-a")
    assert [out.session_id for out in made.screen.sent] == ["sess-b"]


# A question: the session is parked, and the question is open.

ASKING = with_rules(ASK_PUT)


def asking_service(clock: JumpingClock | None = None) -> tuple[Service, Scene]:
    scene = scene_of(asks(put("notes", "made-up")), clock=clock)
    return Service(scene.loop, spec=ASKING), scene


def ask_of() -> ApprovalAsk:
    return ApprovalAsk(
        approval_id="0123456789abcdef",
        summary="put asks for your yes.",
        code_reason=None,
        expires_at="2026-11-26T08:35:12.345Z",
    )


def test_a_run_that_asks_parks_its_session_and_opens_its_question() -> None:
    made, _ = asking_service()

    async def scenario() -> None:
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        await made.work_until(lambda: bool(made.ready.parked) and bool(made.phone.sent))

    asyncio.run(scenario())
    (until,) = made.ready.parked.values()
    assert until is not None
    question = made.questions.of("sess-a")
    assert question is not None
    assert [out.text for out in made.phone.sent] == [question.text]
    assert not made.ready.is_ready("sess-a")
    # Sent by the sender, so not shown a second time.
    assert [out.maybe_duplicate for out in made.phone.sent] == [False]
    assert until > AT_1


def test_a_press_of_yes_on_the_phone_takes_the_session_up_and_runs_the_call() -> None:
    made, scene = asking_service()

    async def scenario() -> None:
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        await made.work_until(lambda: bool(made.ready.parked) and bool(made.phone.sent))
        question = made.questions.of("sess-a")
        assert question is not None and question.approval is not None
        at = utc_text(made.loop.clock.now())
        pressed = dataclasses.replace(
            chat("p1", "sess-a", "telegram", at),
            kind="approval_answer",
            approval_id=question.approval.approval_id,
            answer="yes",
        )
        await made.say(pressed)
        await made.work_until(lambda: len(made.phone.sent) >= 2)

    asyncio.run(scenario())
    # The question went with its buttons, and the press said yes to it.
    assert made.phone.sent[0].kind == "approval_request"
    assert made.questions.of("sess-a") is None
    assert scene.world.texts == {"notes": "made-up"}
    assert made.phone.sent[-1].text == ("Done.\n\n[Changed: put notes.]")


def test_a_message_for_a_parked_session_takes_it_up_again() -> None:
    made, _ = asking_service()

    async def scenario() -> None:
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        await made.work_until(lambda: bool(made.ready.parked) and bool(made.phone.sent))
        await made.say(chat("n2", "sess-a", "telegram", AT_2))
        await made.work_until(lambda: len(made.phone.sent) >= 3)

    asyncio.run(scenario())
    # The other message set the question aside, and the run answered it.
    assert made.questions.of("sess-a") is None
    assert made.ready.parked == {}


def test_a_parked_session_is_taken_up_when_its_question_closes() -> None:
    clock = JumpingClock()
    made, _ = asking_service(clock)

    async def scenario() -> None:
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        await made.work_until(lambda: bool(made.ready.parked) and bool(made.phone.sent))
        (until,) = made.ready.parked.values()
        assert until is not None
        await made.work_until(
            lambda: made.questions.of("sess-a") is None and len(made.phone.sent) >= 2,
            most_s=24 * 3600,
        )
        assert utc_text(clock.now()) >= until

    asyncio.run(scenario())
    assert made.questions.of("sess-a") is None
    # The question's closing notice went out.
    assert len(made.phone.sent) >= 2


def test_a_question_sent_before_this_process_is_shown_once_more_as_a_repeat() -> None:
    made, scene = asking_service()

    async def scenario() -> list[Outbound]:
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        await made.work_until(lambda: bool(made.ready.parked) and bool(made.phone.sent))
        # A new process on the same stores: the question was sent by the
        # one before, and its run still waits.
        again = Service(scene.loop, spec=ASKING)
        assert await again.worker.mark_unfinished() is None
        await again.work_until(lambda: bool(again.ready.parked))
        await again.work_until(lambda: False, most_s=60)
        return again.phone.sent

    (shown,) = asyncio.run(scenario())
    assert shown.maybe_duplicate
    assert shown.text == made.phone.sent[0].text


def test_only_a_question_with_its_approval_is_given_to_the_routing() -> None:
    questions = OpenQuestions()
    plain = Outbound(out_id="a" * 64, session_id="sess-a", kind="notice", text="Ask?")
    asked = dataclasses.replace(
        plain,
        out_id="b" * 64,
        session_id="sess-b",
        kind="approval_request",
        approval=ask_of(),
    )
    questions.put("sess-b", "telegram", asked)
    questions.put("sess-a", "telegram", plain)
    (open_,) = questions.for_routing()
    assert (open_.session_id, open_.channel, open_.ask) == (
        "sess-b",
        "telegram",
        ask_of(),
    )
    questions.remove("sess-b")
    assert questions.for_routing() == ()
    assert questions.of("sess-a") == plain


# Progress, on a channel that can edit what it showed.


def test_a_long_run_shows_its_progress_then_its_end_on_a_channel_with_edits() -> None:
    clock = JumpingClock()
    note = ToolCallPart(id="c1", name="note", arguments={"n": 1})
    loop = in_memory(
        ModelByRequest(in_order(asks(note), DONE)), clock, note_tools(clock, 30)
    )
    made = Service(loop)

    async def scenario() -> None:
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        await made.work_until(lambda: bool(made.phone.sent))

    asyncio.run(scenario())
    lines = [text for _, text in made.phone.progress]
    assert lines[0].startswith("Working: step 1, note. Started ")
    assert lines[-1].startswith("Finished at ")
    assert lines[-1].endswith(" after 2 steps.")
    assert len({run_id for run_id, _ in made.phone.progress}) == 1


def test_a_short_run_and_a_channel_without_edits_show_no_progress() -> None:
    made = service()

    async def scenario() -> None:
        await made.say(
            chat("n1", "sess-a", "telegram", AT_1),
            chat("n2", "sess-b", SCREEN_CHANNEL, AT_2),
        )
        await made.work_until(lambda: bool(made.phone.sent) and bool(made.screen.sent))

    asyncio.run(scenario())
    assert made.phone.progress == []
    assert made.screen.progress == []


def test_a_run_shown_working_before_it_waits_shows_its_end_after_the_answer() -> None:
    clock = JumpingClock()
    note = ToolCallPart(id="c1", name="note", arguments={"n": 1})
    tools = Joined(WorldTools(MadeUpWorld(texts={}), clock), note_tools(clock, 30))
    played = in_order(asks(note), asks(put("notes", "made-up", "c2")), DONE, DONE)
    made = Service(in_memory(ModelByRequest(played), clock, tools), spec=ASKING)

    async def scenario() -> list[str]:
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        await made.work_until(lambda: bool(made.ready.parked) and bool(made.phone.sent))
        before = [text for _, text in made.phone.progress]
        # The answer ends the run at once, before any line of its own turn.
        await made.say(chat("n2", "sess-a", "telegram", AT_2))
        await made.work_until(
            lambda: made.ready.parked == {} and len(made.phone.sent) >= 2
        )
        return before

    before = asyncio.run(scenario())
    assert before and all(line.startswith("Working: ") for line in before)
    lines = [text for _, text in made.phone.progress]
    assert lines[-1].startswith("Finished at ")
    assert len({run_id for run_id, _ in made.phone.progress}) == 1


# After the job's row was claimed, so only its due time puts the job last.
AFTER_CLAIM = "2026-11-26T09:10:00.000Z"


def test_a_job_s_brief_runs_on_its_job_s_spec_and_is_settled() -> None:
    made = service(CHAT_LANE, BACKGROUND_LANE)
    row = job_row()

    async def scenario() -> None:
        assert await made.ledger.record_tick((row,), {}, ()) is None
        await made.say(
            job_inbound(row, None), chat("n1", "sess-other", "elsewhere", AFTER_CLAIM)
        )
        await made.work_until(lambda: bool(made.settled and made.screen.sent))

    asyncio.run(scenario())
    # The job's reply goes where its job says, on its job's spec.
    assert [out.session_id for out in made.phone.sent] == [JOB_SESSION]
    assert made.job_specs == [(row, False)]
    assert made.specs == [False]
    assert made.settled == [row]


def test_a_line_kept_here_in_a_job_s_session_keeps_its_run_here() -> None:
    made = service(BACKGROUND_LANE)
    row = job_row()

    async def scenario() -> None:
        assert await made.ledger.record_tick((row,), {}, ()) is None
        typed = chat("t1", JOB_SESSION, "terminal", AFTER_CLAIM)
        # It joins the run the brief starts, as the brief came first.
        kept_here = dataclasses.replace(typed, kept_here=True)
        await made.say(job_inbound(row, None), kept_here)
        await made.work_until(lambda: bool(made.job_specs))

    asyncio.run(scenario())
    assert made.job_specs[0] == (row, True)


EARLIER_KEY = "morning-notes@2026-11-26T07:00:00Z"
EARLIER_JOB = dataclasses.replace(
    job_row(),
    key=EARLIER_KEY,
    due_at="2026-11-26T07:00:00.000Z",
    session_id=job_session_id(EARLIER_KEY),
)


def test_a_job_s_session_left_open_by_a_kill_keeps_its_due_time_s_place() -> None:
    made = service(BACKGROUND_LANE)
    row = job_row()
    earlier = job_session_id(EARLIER_KEY)

    async def scenario() -> list[str]:
        assert await made.ledger.record_tick((row, EARLIER_JOB), {}, ()) is None
        at = utc_text(made.loop.clock.now())
        started = NewEvent(
            SESSION_STARTED,
            READ_VERSION[SESSION_STARTED],
            {"channel": "jobs", "mode": None},
            at,
        )
        opened = {**OPEN_RUN, "trigger": "job"}
        cut_off = NewEvent(
            RUN_STARTED, READ_VERSION[RUN_STARTED], opened, at, run_id="r1"
        )
        saved = await made.loop.log.append(JOB_SESSION, (started, cut_off), 0)
        assert not isinstance(saved, Failure), saved
        assert await made.worker.mark_unfinished() is None
        # Due before the one cut off, so it still goes first.
        await made.say(job_inbound(EARLIER_JOB, None))
        await made.work_until(lambda: len(made.phone.sent) == 2)
        ends = [
            (event.pos, session_id)
            for session_id in (JOB_SESSION, earlier)
            for event in await made.events(session_id)
            if event.type == RUN_END
        ]
        return [session_id for _, session_id in sorted(ends)]

    assert asyncio.run(scenario()) == [earlier, JOB_SESSION]


SHADOW_SESSION = shadow_session_id(CANDIDATE, job_row().key)


class EditingEverywhere(Service):
    """A service whose every channel can show progress."""

    def pick(self, channel: str, session_id: str) -> Channel | None:
        del channel, session_id
        return self.phone


def test_a_rehearsal_goes_after_every_job_shows_nothing_and_settles_nothing() -> None:
    clock = JumpingClock()
    note = ToolCallPart(id="c1", name="note", arguments={"n": 1})
    played = in_order(DONE, asks(note), DONE, DONE)
    made = EditingEverywhere(
        in_memory(ModelByRequest(played), clock, note_tools(clock, 30)),
        lanes=(BACKGROUND_LANE,),
    )
    row = job_row()
    # Who your /stop on the job's channel reaches while the rehearsal runs.
    stops: set[str | None] = set()

    def stop_seen() -> bool:
        if made.ready.working == SHADOW_SESSION:
            stops.add(made.worker.working_session(row.deliver_to))
        return False

    async def scenario() -> list[str]:
        assert await made.ledger.record_tick((row,), {}, ()) is None
        await made.say(shadow_inbound(row, CANDIDATE), job_inbound(row, None))
        await made.work_until(stop_seen, most_s=120)
        return run_order(
            {sid: await made.events(sid) for sid in (JOB_SESSION, SHADOW_SESSION)}
        )

    assert asyncio.run(scenario()) == [JOB_SESSION, SHADOW_SESSION]
    assert made.rehearsed == [row]
    # Only the job's run is settled, and only its reply is sent.
    assert made.settled == [row]
    assert [out.session_id for out in made.phone.sent] == [JOB_SESSION]
    # The rehearsal ran past the first progress line's time and showed none.
    assert made.phone.progress == []
    assert stops == {SHADOW_SESSION}


def test_a_rehearsal_whose_job_s_brief_is_not_in_yet_waits_for_it() -> None:
    made = service(BACKGROUND_LANE)
    row = job_row()

    async def scenario() -> tuple[tuple[Event, ...], list[str]]:
        assert await made.ledger.record_tick((row,), {}, ()) is None
        # As after a kill between the rehearsal's put and the brief's.
        await made.say(shadow_inbound(row, CANDIDATE))
        await made.work_until(lambda: False, most_s=60)
        before = await made.events(SHADOW_SESSION)
        await made.say(job_inbound(row, None))
        await made.work_until(lambda: False, most_s=120)
        return before, run_order(
            {sid: await made.events(sid) for sid in (JOB_SESSION, SHADOW_SESSION)}
        )

    before, order = asyncio.run(scenario())
    assert before == ()
    assert order == [JOB_SESSION, SHADOW_SESSION]


def test_a_rehearsal_whose_shadow_is_over_uses_up_its_brief_with_no_run() -> None:
    made = service(BACKGROUND_LANE)
    made.in_shadow = False
    row = job_row()

    async def scenario() -> tuple[tuple[Event, ...], tuple[InboxEntry, ...]]:
        assert await made.ledger.record_tick((row,), {}, ()) is None
        await made.say(shadow_inbound(row, CANDIDATE), job_inbound(row, None))
        await made.work_until(lambda: False, most_s=60)
        pending = await made.loop.inbox.pending()
        assert not isinstance(pending, Failure)
        return await made.events(SHADOW_SESSION), pending

    events, pending = asyncio.run(scenario())
    assert [event.type for event in events] == [SESSION_STARTED]
    assert pending == ()
    # Asked once: the used-up brief is never taken again.
    assert made.rehearsed == [row]


def test_a_rehearsal_left_open_by_a_kill_is_known_at_the_start_and_goes_last() -> None:
    made = service(BACKGROUND_LANE)
    row = job_row()

    async def scenario() -> list[str]:
        assert await made.ledger.record_tick((row,), {}, ()) is None
        brief = shadow_inbound(row, CANDIDATE)
        at = utc_text(made.loop.clock.now())
        started = NewEvent(
            SESSION_STARTED,
            READ_VERSION[SESSION_STARTED],
            {"channel": "shadow", "mode": None},
            at,
        )
        # A rehearsal's run start, with no config of its own named.
        payload = {
            "trigger": "shadow",
            "attempt": 0,
            "kept_here": False,
            "check": CLAIMS_CHECK,
        }
        version = READ_VERSION[RUN_STARTED]
        cut_off = NewEvent(RUN_STARTED, version, payload, at, run_id="r1")
        message = NewEvent(
            USER_MESSAGE,
            READ_VERSION[USER_MESSAGE],
            user_message_payload(brief),
            at,
            run_id="r1",
            event_id=inbound_event_id(brief.channel, brief.native_id),
        )
        saved = await made.loop.log.append(
            SHADOW_SESSION, (started, cut_off, message), 0
        )
        assert not isinstance(saved, Failure), saved
        assert await made.worker.mark_unfinished() is None
        await made.say(job_inbound(row, None))
        await made.work_until(lambda: False, most_s=100)
        ends = [
            (event.pos, session_id)
            for session_id in (JOB_SESSION, SHADOW_SESSION)
            for event in await made.events(session_id)
            if event.type == RUN_END
        ]
        return [session_id for _, session_id in sorted(ends)]

    assert asyncio.run(scenario()) == [JOB_SESSION, SHADOW_SESSION]
    assert made.rehearsed == [row]


def your_rehearsal() -> OccurrenceRow:
    """Give the row of a rehearsal you asked for, of the made-up job."""
    key = job_row().key + REHEARSAL_KEY_END
    return dataclasses.replace(job_row(), key=key, session_id=rehearsal_session_id(key))


def test_a_rehearsal_whose_job_was_sent_out_as_it_waited_still_runs_here() -> None:
    made = service(BACKGROUND_LANE)
    made.spec = on_this_mac(SPEC, kept_here=False)
    row = your_rehearsal()
    # Its brief went in while the job was kept. The row is of the job as it is now.
    made.yours[row.key] = row
    session_id = rehearsal_session_id(row.key)

    async def scenario() -> tuple[Event, ...]:
        await made.say(owner_rehearsal_inbound(row_kept_here(row, True)))
        await made.work_until(lambda: False, most_s=60)
        assert await made.loop.inbox.pending() == ()
        return await made.events(session_id)

    assert asyncio.run(scenario())[-1].type == RUN_END
    assert [job_of(each).kept_here for each in made.rehearsed] == [True]


def test_a_changed_message_kept_here_ends_the_open_run_and_is_not_read_in_it() -> None:
    made, scene = asking_service()
    model = cast(ModelByRequest, scene.loop.model)

    async def scenario() -> tuple[Event, ...]:
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        await made.work_until(lambda: bool(made.ready.parked) and bool(made.phone.sent))
        asked = len(model.requests)
        (first,) = [e for e in await made.events("sess-a") if e.type == USER_MESSAGE]
        edited = dataclasses.replace(
            chat("n2", "sess-a", "telegram", AT_2),
            text="Edited",
            kept_here=True,
            replaces=first.event_id,
        )
        await made.say(edited)
        await made.work_until(lambda: made.questions.of("sess-a") is None)
        assert len(model.requests) == asked
        return await made.events("sess-a")

    events = asyncio.run(scenario())
    assert any(event.type == RUN_END for event in events)


def test_a_rehearsal_you_asked_for_runs_with_no_job_s_session() -> None:
    made = service(BACKGROUND_LANE)
    row = your_rehearsal()
    made.yours[row.key] = row
    session_id = rehearsal_session_id(row.key)

    async def scenario() -> tuple[Event, ...]:
        # No ledger row and no job's brief: the rehearsal waits for neither.
        await made.say(owner_rehearsal_inbound(row))
        await made.work_until(lambda: False, most_s=60)
        return await made.events(session_id)

    events = asyncio.run(scenario())
    assert [e.payload["trigger"] for e in events if e.type == RUN_STARTED] == ["shadow"]
    assert [e.type for e in events if e.type == RUN_END] == [RUN_END]
    assert made.rehearsed == [row]
    # Nothing is settled and nothing is sent.
    assert made.settled == []
    assert made.phone.sent == []


def test_a_rehearsal_you_asked_for_whose_job_is_gone_uses_up_its_brief() -> None:
    made = service(BACKGROUND_LANE)
    row = your_rehearsal()

    async def scenario() -> tuple[tuple[Event, ...], tuple[InboxEntry, ...]]:
        await made.say(owner_rehearsal_inbound(row))
        await made.work_until(lambda: False, most_s=60)
        pending = await made.loop.inbox.pending()
        assert not isinstance(pending, Failure)
        return await made.events(rehearsal_session_id(row.key)), pending

    events, pending = asyncio.run(scenario())
    assert [event.type for event in events] == [SESSION_STARTED]
    assert pending == ()
    assert made.rehearsed == []


def test_a_re_run_whose_first_run_is_gone_uses_up_its_brief() -> None:
    made = service(BACKGROUND_LANE)
    asked_at = datetime(2026, 11, 26, 7, 35, 12, tzinfo=UTC)
    key = from_step_key("chat", asked_at, FromStep("run-gone", 2))
    session_id = rehearsal_session_id(key)

    async def scenario() -> tuple[tuple[Event, ...], tuple[InboxEntry, ...]]:
        await made.say(from_step_inbound(key, "2026-11-26T07:35:12.000Z", False))
        await made.work_until(lambda: False, most_s=60)
        pending = await made.loop.inbox.pending()
        assert not isinstance(pending, Failure)
        return await made.events(session_id), pending

    events, pending = asyncio.run(scenario())
    assert [event.type for event in events] == [SESSION_STARTED]
    assert pending == ()


def test_a_message_kept_here_waits_for_the_run_after_one_a_model_elsewhere_reads() -> (
    None
):
    # You chose a model on this Mac in the moment the run before it started.
    made, _ = asking_service()

    async def scenario() -> tuple[Event, ...]:
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        await made.work_until(lambda: bool(made.ready.parked))
        kept = dataclasses.replace(
            chat("n2", "sess-a", "telegram", AT_2), kept_here=True, text="Kept here."
        )
        await made.say(kept)
        asked = len(made.specs)
        await made.work_until(lambda: False, most_s=60)
        # It neither goes to that run's model nor keeps the worker busy.
        assert len(made.specs) == asked
        assert not [e for e in await made.events("sess-a") if kept.text in str(e)]
        await made.work_until(
            lambda: any("Done, privately." in sent.text for sent in made.phone.sent),
            most_s=3_600,
        )
        return await made.events("sess-a")

    starts = [
        e.payload["kept_here"] for e in asyncio.run(scenario()) if e.type == RUN_STARTED
    ]
    assert starts == [False, True]
