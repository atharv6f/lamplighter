"""The simulated Mac's clocks: the loop's time, a sleep of the machine and a step."""

import asyncio
from collections.abc import Callable
from datetime import timedelta

from tests.sim.clock import START, SimClock
from tests.sim.loop import LoopTime, VirtualLoop

HOUR_S = 3600.0


def test_the_clocks_follow_the_loop() -> None:
    loop_time = LoopTime()
    clock = SimClock(loop_time)

    async def scene() -> None:
        await clock.sleep(90)

    asyncio.run(scene(), loop_factory=lambda: VirtualLoop(loop_time))
    assert clock.monotonic() == 90
    assert clock.now() == START + timedelta(seconds=90)


def test_a_sleep_of_the_machine_makes_a_timer_late_on_the_mac_s_clocks() -> None:
    # A timer armed for a minute fires at its own loop time. The Mac slept an
    # hour in between, so on the clocks the service reads it fired an hour late.
    loop_time = LoopTime()
    clock = SimClock(loop_time)

    async def scene() -> float:
        loop = asyncio.get_running_loop()
        loop.call_later(10, clock.sleep_machine, HOUR_S)
        await clock.sleep(60)
        return loop.time()

    fired_at = asyncio.run(scene(), loop_factory=lambda: VirtualLoop(loop_time))
    assert fired_at == 60
    assert clock.monotonic() == 60 + HOUR_S
    assert clock.now() == START + timedelta(seconds=60 + HOUR_S)


def test_a_step_moves_only_the_wall_clock() -> None:
    clock = SimClock(LoopTime())
    clock.step_wall(-HOUR_S)
    assert clock.monotonic() == 0
    assert clock.now() == START - timedelta(hours=1)


def _woke_at(change: Callable[[SimClock], None]) -> float:
    """Give the loop time a sleep until one hour in wakes, with `change` at 10 s."""
    loop_time = LoopTime()
    clock = SimClock(loop_time)

    async def scene() -> float:
        loop = asyncio.get_running_loop()
        loop.call_later(10, change, clock)
        await clock.sleep_until(START + timedelta(hours=1))
        return loop.time()

    return asyncio.run(scene(), loop_factory=lambda: VirtualLoop(loop_time))


def test_a_step_forward_wakes_a_wall_sleeper_at_its_next_reading() -> None:
    assert _woke_at(lambda clock: clock.step_wall(2 * HOUR_S)) == 15


def test_a_step_back_holds_a_wall_sleeper() -> None:
    assert _woke_at(lambda clock: clock.step_wall(-HOUR_S)) == 2 * HOUR_S


def test_a_sleep_of_the_machine_wakes_a_wall_sleeper_at_its_next_reading() -> None:
    assert _woke_at(lambda clock: clock.sleep_machine(2 * HOUR_S)) == 15
