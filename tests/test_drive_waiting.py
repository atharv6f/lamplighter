"""The driver while a question waits: it shows it, waits in steps, leaves it open."""

import asyncio
import dataclasses
from collections.abc import Sequence

from lamplighter.adapters import ScriptedChannel
from lamplighter.core import TurnParts, Wake, drive
from lamplighter.core.question import stays_open_text
from lamplighter.ports import Clock, Event, Failure, Outbound, utc_text
from tests.question_kit import (
    ASK_PUT,
    Scene,
    asks,
    of_type,
    put,
    scene_of,
    typed,
    with_rules,
)
from tests.run_history import SESSION, inbound
from tests.turn_parts_kit import same_parts
from tests.waiting_clock import JumpingClock

ASKING = with_rules(ASK_PUT)


class CountedWake(Wake):
    """A wake that writes down how long each wait for an answer may last."""

    def __init__(self) -> None:
        super().__init__()
        self.steps: list[float] = []

    async def wait_at_most(self, seconds: float, clock: Clock) -> None:
        self.steps.append(seconds)
        await super().wait_at_most(seconds, clock)


class Screen:
    """What one drive showed: the channel's sends, the prompts and the lines."""

    def __init__(self, scene: Scene) -> None:
        self.channel = ScriptedChannel([], scene.loop.clock)
        self.prompts = 0
        self.lines: list[str] = []

    def prompt(self) -> None:
        self.prompts += 1

    @property
    def sent(self) -> list[Outbound]:
        return self.channel.sent


def counted_scene() -> tuple[Scene, JumpingClock]:
    clock = JumpingClock()
    return scene_of(asks(put("notes", "made-up")), clock=clock), clock


async def driven(scene: Scene, screen: Screen, wake: Wake) -> Failure | None:
    return await drive(
        SESSION,
        scene.loop.deps,
        same_parts(ASKING, scene.loop.deps),
        screen.channel,
        wake,
        screen.prompt,
        screen.lines.append,
    )


def questions(sent: list[Outbound]) -> list[Outbound]:
    return [out for out in sent if "asks for your yes" in out.text]


def test_with_input_ended_the_question_is_shown_and_stays_open() -> None:
    scene, _ = counted_scene()
    screen = Screen(scene)

    async def body() -> None:
        await scene.say(inbound("m1", "Write it."))
        wake = Wake()
        wake.end_input()
        assert await driven(scene, screen, wake) is None

    asyncio.run(body())
    events = asyncio.run(scene.events())
    (asked,) = of_type(events, "approval_asked")
    assert of_type(events, "approval_expired", "approval_superseded") == []
    (question,) = questions(screen.sent)
    assert not question.maybe_duplicate
    assert screen.lines == [stays_open_text(str(asked.payload["expires_at"]))]
    assert screen.prompts == 0
    scene.close()


def test_a_question_sent_before_a_restart_is_shown_again_as_a_maybe_repeat() -> None:
    scene, _ = counted_scene()
    first, second = Screen(scene), Screen(scene)

    async def body() -> None:
        await scene.say(inbound("m1", "Write it."))
        for screen in (first, second):
            wake = Wake()
            wake.end_input()
            assert await driven(scene, screen, wake) is None

    asyncio.run(body())
    (shown,) = questions(first.sent)
    (again,) = questions(second.sent)
    assert again == dataclasses.replace(shown, maybe_duplicate=True)
    assert len(second.lines) == 1
    scene.close()


def test_with_no_answer_it_waits_in_steps_shows_the_prompt_once_and_then_closes() -> (
    None
):
    scene, _ = counted_scene()
    screen = Screen(scene)
    wake = CountedWake()

    async def body() -> None:
        await scene.say(inbound("m1", "Write it."))
        driving = asyncio.ensure_future(driven(scene, screen, wake))
        # Once the question has closed and the run has ended, the driver
        # waits at the prompt for the next message: input ends there.
        while not of_type(await scene.events(), "run_end"):
            await asyncio.sleep(0)
        wake.end_input()
        assert await driving is None

    asyncio.run(body())
    events = asyncio.run(scene.events())
    assert len(of_type(events, "approval_expired")) == 1
    # The time left is read again after each step, so the last is what was
    # left, and the pass after it closes the question.
    *steps, last = wake.steps
    assert steps == [60] * 29
    assert 59 < last < 60
    # The prompt for the question once, and once more at the end.
    assert screen.prompts == 2
    assert len(questions(screen.sent)) == 1
    assert scene.world.texts == {}
    scene.close()


def test_an_answer_wakes_the_driver_and_the_call_runs() -> None:
    scene, clock = counted_scene()
    screen = Screen(scene)
    wake = CountedWake()

    async def body() -> None:
        await scene.say(inbound("m1", "Write it."))
        driving = asyncio.ensure_future(driven(scene, screen, wake))
        while screen.prompts == 0:
            await asyncio.sleep(0)
        await scene.say(typed("m2", "yes", utc_text(clock.now())))
        wake.wake()
        while not of_type(await scene.events(), "run_end"):
            await asyncio.sleep(0)
        wake.end_input()
        assert await driving is None

    asyncio.run(body())
    assert scene.world.texts == {"notes": "made-up"}
    assert wake.steps[:1] == [60]
    scene.close()


def test_each_turn_takes_its_parts_for_the_sessions_log_as_it_is() -> None:
    scene, _ = counted_scene()
    given: list[tuple[str, ...]] = []

    async def noted(events: Sequence[Event]) -> TurnParts | Failure:
        given.append(tuple(event.type for event in events))
        return TurnParts(ASKING, scene.loop.deps, None)

    async def body() -> None:
        await scene.say(inbound("m1", "Write it."))
        # A second drive, as after a restart, finds the run open.
        for _ in range(2):
            wake = Wake()
            wake.end_input()
            screen = Screen(scene)
            assert (
                await drive(
                    SESSION,
                    scene.loop.deps,
                    noted,
                    screen.channel,
                    wake,
                    screen.prompt,
                    screen.lines.append,
                )
                is None
            )

    asyncio.run(body())
    first, again = given
    assert "run_started" not in first
    # So a run that is open keeps the config it started on.
    assert {"run_started", "approval_asked"} <= set(again)
    scene.close()
