"""The clock port's promises, on the Mac's clock, the fakes and the simulated one."""

import asyncio
from datetime import timedelta

import pytest

from lamplighter.adapters import SystemClock
from lamplighter.ports import Clock
from tests.fake_clock import FakeClock
from tests.sim.clock import SimClock
from tests.sim.loop import LoopTime, VirtualLoop
from tests.waiting_clock import WaitingClock, settle


@pytest.mark.parametrize("clock", [SystemClock(), FakeClock()], ids=["system", "fake"])
def test_a_clock_never_wakes_before_its_time(clock: Clock) -> None:
    async def scene() -> None:
        for gap_ms in (0, 1, 30, 120):
            when = clock.now() + timedelta(milliseconds=gap_ms)
            await clock.sleep_until(when)
            assert clock.now() >= when

    asyncio.run(scene())


def test_the_fake_returns_at_once_for_a_time_gone_by() -> None:
    clock = FakeClock()
    before = clock.now()
    asyncio.run(clock.sleep_until(before - timedelta(hours=1)))
    assert (clock.now(), clock.seconds) == (before, 0.0)


def test_the_system_clock_returns_at_once_for_a_time_gone_by() -> None:
    clock = SystemClock()

    async def scene() -> float:
        started = clock.monotonic()
        await clock.sleep_until(clock.now() - timedelta(hours=1))
        return clock.monotonic() - started

    assert asyncio.run(scene()) < 0.05


def test_the_system_clock_reads_the_wall_again_after_each_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A wall clock that jumps forward, as after a sleep of the Mac, ends the
    # wait at the next step and not at the old deadline.
    import lamplighter.adapters.system_clock as module

    clock = SystemClock()
    start = clock.now()
    readings = iter([start, start, start + timedelta(hours=7)])
    waits: list[float] = []

    async def no_wait(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(clock, "now", lambda: next(readings))
    monkeypatch.setattr(module.asyncio, "sleep", no_wait)
    asyncio.run(clock.sleep_until(start + timedelta(hours=6)))
    assert waits == [module.STEP_S, module.STEP_S]


def test_a_cancel_ends_the_system_clock_s_wait() -> None:
    clock = SystemClock()

    async def scene() -> bool:
        task = asyncio.create_task(clock.sleep_until(clock.now() + timedelta(hours=1)))
        await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.wait([task])
        return task.cancelled()

    assert asyncio.run(scene())


def test_the_fake_wakes_only_once_time_reaches_the_wake() -> None:
    async def scene() -> None:
        clock = WaitingClock()
        task = asyncio.create_task(clock.sleep_until(clock.now() + timedelta(hours=6)))
        await clock.advance(6 * 3600 - 1)
        assert not task.done()
        await clock.advance(1)
        await settle()
        assert task.done()

    asyncio.run(scene())


def test_six_hours_of_sleep_and_a_wake_in_one_line() -> None:
    async def scene() -> None:
        clock = WaitingClock()
        when = clock.now() + timedelta(hours=6)
        task = asyncio.create_task(clock.sleep_until(when))
        await clock.advance(6 * 3600 + 30)
        await asyncio.wait([task])
        assert clock.now() >= when

    asyncio.run(scene())


def test_the_fake_s_sleepers_wake_by_time_and_ties_in_the_order_made() -> None:
    async def scene() -> list[str]:
        clock = WaitingClock()
        woke: list[str] = []
        base = clock.now()

        async def sleeper(name: str, minutes: int) -> None:
            await clock.sleep_until(base + timedelta(minutes=minutes))
            woke.append(name)

        tasks = [
            asyncio.create_task(sleeper(name, minutes))
            for name, minutes in (("c", 9), ("a", 3), ("b1", 5), ("b2", 5))
        ]
        await settle()
        await clock.advance(3600)
        await asyncio.gather(*tasks)
        return woke

    assert asyncio.run(scene()) == ["a", "b1", "b2", "c"]


def test_a_step_of_the_wall_wakes_only_wall_sleepers_it_passes() -> None:
    async def scene() -> None:
        clock = WaitingClock()
        wall = asyncio.create_task(clock.sleep_until(clock.now() + timedelta(hours=1)))
        later = asyncio.create_task(clock.sleep_until(clock.now() + timedelta(hours=3)))
        timer = asyncio.create_task(clock.sleep(60))
        await clock.step_wall(-3600)
        assert not wall.done()
        await clock.step_wall(2 * 3600)
        assert wall.done()
        assert not later.done()
        assert not timer.done()
        assert clock.monotonic() == 0
        for task in (later, timer):
            task.cancel()
        await asyncio.wait([later, timer])

    asyncio.run(scene())


def test_a_cancel_ends_the_fake_s_wait() -> None:
    async def scene() -> None:
        clock = WaitingClock()
        task = asyncio.create_task(clock.sleep_until(clock.now() + timedelta(hours=1)))
        await settle()
        task.cancel()
        await clock.advance(7200)
        assert task.cancelled()

    asyncio.run(scene())


def test_the_simulated_clock_never_wakes_before_its_time() -> None:
    loop_time = LoopTime()
    clock: Clock = SimClock(loop_time)

    async def scene() -> None:
        for gap_ms in (0, 1, 30, 120, 6 * 3600 * 1000):
            when = clock.now() + timedelta(milliseconds=gap_ms)
            await clock.sleep_until(when)
            assert clock.now() >= when

    asyncio.run(scene(), loop_factory=lambda: VirtualLoop(loop_time))


def test_the_simulated_clock_returns_at_once_for_a_time_gone_by() -> None:
    loop_time = LoopTime()
    clock = SimClock(loop_time)
    before = clock.now()
    asyncio.run(
        clock.sleep_until(before - timedelta(hours=1)),
        loop_factory=lambda: VirtualLoop(loop_time),
    )
    assert (clock.now(), clock.monotonic()) == (before, 0.0)


def test_a_cancel_ends_the_simulated_clock_s_wait() -> None:
    loop_time = LoopTime()
    clock = SimClock(loop_time)

    async def scene() -> bool:
        task = asyncio.create_task(clock.sleep_until(clock.now() + timedelta(hours=1)))
        await asyncio.sleep(60)
        task.cancel()
        await asyncio.wait([task])
        return task.cancelled()

    assert asyncio.run(scene(), loop_factory=lambda: VirtualLoop(loop_time))
    assert loop_time.seconds == 60
