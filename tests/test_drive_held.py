"""The driver while a call is held: it shows the hold once and looks again in steps."""

import asyncio

from lamplighter.core import Wake, drive
from lamplighter.core.hold_step import STILL_HELD
from lamplighter.ports import Failure
from tests.question_kit import Scene, asks, of_type, scene_of, send
from tests.run_history import SESSION, inbound
from tests.test_drive_waiting import CountedWake, Screen
from tests.test_keep_here import HERE
from tests.turn_parts_kit import same_parts


def held_scene(on: list[bool]) -> Scene:
    scene = scene_of(asks(send("news")))
    scene.loop.keep_here = lambda: on[0]
    return scene


async def driven(scene: Scene, screen: Screen, wake: Wake) -> Failure | None:
    return await drive(
        SESSION,
        scene.loop.deps,
        same_parts(HERE, scene.loop.deps),
        screen.channel,
        wake,
        screen.prompt,
        screen.lines.append,
    )


def test_with_input_ended_the_hold_is_shown_and_the_call_stays_held() -> None:
    scene = held_scene([True])
    screen = Screen(scene)

    async def body() -> None:
        await scene.say(inbound("m1", "Look it up."))
        wake = Wake()
        wake.end_input()
        assert await driven(scene, screen, wake) is None

    asyncio.run(body())
    held, still = screen.lines
    assert held.startswith("[Held: send .")
    assert still == STILL_HELD
    assert scene.sent == []
    scene.close()


def test_the_driver_looks_again_each_minute_and_runs_the_call_once_let_go() -> None:
    on = [True]
    scene = held_scene(on)
    screen = Screen(scene)
    wake = CountedWake()

    async def body() -> None:
        await scene.say(inbound("m1", "Look it up."))
        driving = asyncio.ensure_future(driven(scene, screen, wake))
        while len(wake.steps) < 3:
            await asyncio.sleep(0)
        on[0] = False
        while not of_type(await scene.events(), "run_end"):
            await asyncio.sleep(0)
        wake.end_input()
        assert await driving is None

    asyncio.run(body())
    assert wake.steps[:3] == [60, 60, 60]
    # The hold is shown once, however many times the driver looked again.
    assert len([line for line in screen.lines if line.startswith("[Held:")]) == 1
    assert scene.sent == ["news"]
    scene.close()
