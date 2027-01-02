"""What a job's run put aside, carried on by the service's workers."""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from lamplighter.adapters import MadeUpWorld, ScriptedReply, WorldTools
from lamplighter.core import NO_CONFIG, Deps
from lamplighter.core.job_ending import END_JOB, job_run_spec
from lamplighter.core.job_runs import job_inbound, settle
from lamplighter.core.put_aside import FOLLOW_UP
from lamplighter.core.run_configs import TurnParts
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.session_lanes import BACKGROUND_LANE, CHAT_LANE, Lane
from lamplighter.ports import (
    CheckRef,
    Event,
    Failure,
    OccurrenceRow,
    utc_text,
)
from tests.job_life_kit import ends, says
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import ASK_PUT, asks, put, with_rules
from tests.run_history import inbound
from tests.test_job_runs import SESSION, row_of
from tests.test_service_worker import Service
from tests.waiting_clock import JumpingClock

CHAT = with_rules(ASK_PUT)
JOB = dataclasses.replace(
    job_run_spec(CHAT),
    wake=CheckRef("notes-new", "b" * 64),
    hold_lapses_at="2026-11-26T10:00:00.000Z",
    approval_ms=86_400_000,
)
FIRST = (asks(put("milk", "one")), ends(), says("It waits for your yes."))

NO_SETTINGS = Failure(
    kind="needs_user", effect="none", message=NO_CONFIG, source="config"
)


class LoopOfJobs(Loop):
    """The loop's ports, with the ledger of the jobs' runs among them."""

    @property
    def deps(self) -> Deps:
        return dataclasses.replace(super().deps, jobs=self.jobs)


@dataclass
class Asides(Service):
    """A service with one job, whose settings are not a chat's."""

    lanes: tuple[Lane, ...] = (CHAT_LANE, BACKGROUND_LANE)
    # Whether a config is in use, which a run needs to start.
    in_use: bool = True

    def job_spec(self, row: OccurrenceRow, kept_here: bool) -> RunSpec:
        self.job_specs.append((row, kept_here))
        # Its wake test has run by the time the brief starts the run.
        return dataclasses.replace(JOB, wake=None) if self.waits_for_brief else JOB

    waits_for_brief: bool = True
    # How many times a worker took up a session.
    turns: int = 0

    async def run_parts(
        self, events: Sequence[Event], job: OccurrenceRow | None, kept_here: bool
    ) -> TurnParts | Failure:
        self.turns += 1
        if not self.in_use:
            return NO_SETTINGS
        return await super().run_parts(events, job, kept_here)

    async def settle(self, row: OccurrenceRow) -> Failure | None:
        # Once its brief is used up, the job's spec has its wake test again.
        self.waits_for_brief = False
        return await super().settle(row)

    async def start(self) -> OccurrenceRow:
        row = row_of()
        for ledger in (self.ledger, self.loop.jobs):
            assert await ledger.record_tick((row,), {}, ()) is None
        await self.say(job_inbound(row, None))
        await self.work_until(lambda: len(self.settled) == 1)
        return row

    async def answer(self, native_id: str, text: str) -> None:
        at = utc_text(self.loop.clock.now())
        typed = inbound(native_id, text, session=SESSION)
        await self.say(dataclasses.replace(typed, sent_at=at, received_at=at))


def serve(
    *replies: ScriptedReply,
    body: Callable[[Asides], Awaitable[None]],
) -> tuple[Asides, MadeUpWorld, tuple[Event, ...]]:
    """Run the job once, then the body, and give what was saved."""
    clock, world = JumpingClock(), MadeUpWorld(texts={})
    made_of = in_memory(
        ModelByRequest(in_order(*FIRST, *replies)), clock, WorldTools(world, clock)
    )
    made = Asides(LoopOfJobs(**vars(made_of)), spec=CHAT)

    async def scenario() -> tuple[Event, ...]:
        await made.start()
        await body(made)
        return await made.events(SESSION)

    return made, world, asyncio.run(scenario())


def triggers(events: Sequence[Event]) -> list[object]:
    return [e.payload["trigger"] for e in events if e.type == "run_started"]


def ended(events: Sequence[Event]) -> int:
    return sum(event.type == "run_end" for event in events)


async def asked(made: Asides) -> None:
    await made.work_until(lambda: made.questions.of(SESSION) is not None)
    assert made.questions.of(SESSION) is not None


def test_the_worker_asks_after_the_reply_and_does_it_on_your_yes() -> None:
    async def body(made: Asides) -> None:
        await asked(made)
        await made.answer("y1", "yes")
        await made.work_until(lambda: len(made.settled) == 3)

    made, world, events = serve(says("Milk is noted."), body=body)
    assert triggers(events) == ["job", FOLLOW_UP]
    assert ended(events) == 2 and world.texts == {"milk": "one"}
    model = made.loop.deps.models["made-up"]
    assert isinstance(model, ModelByRequest)
    # It isn't the job's run, so it has no tool to say how the job went.
    last = {tool.name for tool in model.requests[-1].tools}
    assert END_JOB not in last and "put" in last


def test_the_job_s_time_settles_while_its_card_waits() -> None:
    async def body(made: Asides) -> None:
        await asked(made)

    made, _world, events = serve(body=body)
    rows = asyncio.run(made.loop.outbox.rows_of(SESSION))
    assert not isinstance(rows, Failure)
    sent = [dataclasses.replace(row, state="sent") for row in rows]
    settled = settle(made.settled[0], events, sent)
    assert settled is not None and not isinstance(settled, Failure)
    assert getattr(settled, "state", None) == "ok"


def test_your_message_gets_a_chat_s_run_and_then_you_are_asked_again() -> None:
    async def body(made: Asides) -> None:
        await asked(made)
        before = len(made.specs)
        await made.answer("m1", "Which shop?")
        await made.work_until(lambda: len(made.settled) >= 4)
        await asked(made)
        assert len(made.specs) > before

    _made, world, events = serve(says("The one on the corner."), body=body)
    assert triggers(events) == ["job", FOLLOW_UP, "message", FOLLOW_UP]
    assert world.texts == {}


def test_with_no_config_in_use_you_are_told_and_the_job_is_not_refused() -> None:
    async def body(made: Asides) -> None:
        made.in_use = False
        await made.work_until(lambda: len(made.phone.sent) == 2)

    made, _world, events = serve(body=body)
    assert triggers(events) == ["job"]
    said = [out.text for out in made.phone.sent]
    assert said[0].startswith("It waits for your yes.")
    assert len(said) == 2
    assert asyncio.run(made.loop.pending()) == ()


def test_a_follow_up_waits_while_all_work_is_paused() -> None:
    async def body(made: Asides) -> None:
        made.paused = True
        await made.work_until(lambda: False, most_s=60)

    _made, _world, events = serve(body=body)
    assert triggers(events) == ["job"]


def test_a_follow_up_waits_quietly_while_a_run_of_yours_asks_you_something() -> None:
    async def body(made: Asides) -> None:
        await asked(made)
        about_milk = made.questions.of(SESSION)
        await made.answer("m1", "What about bread?")
        # Your message ends the card, and its own run asks about another change.
        await made.work_until(
            lambda: made.questions.of(SESSION) not in (None, about_milk)
        )
        turns, about_bread = made.turns, made.questions.of(SESSION)
        await made.work_until(lambda: False, most_s=120)
        # The milk's card waits for that run's end, so nothing is there to do.
        assert made.turns == turns
        await made.answer("n1", "no")
        earlier = (None, about_milk, about_bread)
        await made.work_until(lambda: made.questions.of(SESSION) not in earlier)

    replies = asks(put("bread", "two", "c2")), says("Then I leave the bread.")
    _, world, events = serve(*replies, body=body)
    assert triggers(events) == ["job", FOLLOW_UP, "message", FOLLOW_UP]
    assert world.texts == {} and ended(events) == 3
