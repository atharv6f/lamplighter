"""The jumping loop: timers fire in order at their time, with no real wait."""

import asyncio
import contextlib
import os
import signal
import socket
import time
from pathlib import Path

import pytest

from tests.sim.loop import (
    MOST_TURNS_AT_ONE_TIME,
    Deadlock,
    LoopTime,
    OtherFileInSimulation,
    ProcessInSimulation,
    Spin,
    VirtualLoop,
)

TWO_DAYS_S = 2 * 24 * 3600.0


def test_two_days_of_sleep_take_no_real_time() -> None:
    # Two days is longer than the one wait asyncio ever asks of a selector,
    # 24 hours, so the loop must jump more than once to get there.
    loop_time = LoopTime()

    async def scene() -> float:
        await asyncio.sleep(TWO_DAYS_S)
        return asyncio.get_running_loop().time()

    started = time.monotonic()
    woke_at = asyncio.run(scene(), loop_factory=lambda: VirtualLoop(loop_time))
    assert time.monotonic() - started < 1.0
    assert woke_at == TWO_DAYS_S
    assert loop_time.seconds == TWO_DAYS_S


def test_timers_fire_in_time_order_and_ties_in_the_order_made() -> None:
    async def scene() -> list[tuple[str, float]]:
        loop = asyncio.get_running_loop()
        woke: list[tuple[str, float]] = []

        async def sleeper(name: str, seconds: float) -> None:
            await asyncio.sleep(seconds)
            woke.append((name, loop.time()))

        await asyncio.gather(
            sleeper("c", 900),
            sleeper("a", 30),
            sleeper("b1", 60),
            sleeper("b2", 60),
        )
        return woke

    woke = asyncio.run(scene(), loop_factory=lambda: VirtualLoop(LoopTime()))
    assert woke == [("a", 30), ("b1", 60), ("b2", 60), ("c", 900)]


def test_work_with_no_wait_does_not_move_the_time() -> None:
    loop_time = LoopTime()

    async def scene() -> None:
        for _ in range(100):
            await asyncio.sleep(0)

    asyncio.run(scene(), loop_factory=lambda: VirtualLoop(loop_time))
    assert loop_time.seconds == 0


def test_a_new_loop_starts_where_the_last_one_stopped() -> None:
    loop_time = LoopTime()

    async def nap() -> float:
        await asyncio.sleep(600)
        return asyncio.get_running_loop().time()

    first = asyncio.run(nap(), loop_factory=lambda: VirtualLoop(loop_time))
    second = asyncio.run(nap(), loop_factory=lambda: VirtualLoop(loop_time))
    assert (first, second) == (600, 1200)


def test_a_wait_that_nothing_can_end_is_a_deadlock() -> None:
    async def scene() -> None:
        await asyncio.get_running_loop().create_future()

    with pytest.raises(Deadlock):
        asyncio.run(scene(), loop_factory=lambda: VirtualLoop(LoopTime()))


def test_a_real_file_is_refused() -> None:
    async def scene() -> None:
        ours, theirs = socket.socketpair()
        with ours, theirs:
            asyncio.get_running_loop().add_reader(ours.fileno(), print)

    with pytest.raises(OtherFileInSimulation):
        asyncio.run(scene(), loop_factory=lambda: VirtualLoop(LoopTime()))


def test_a_thread_s_work_runs_in_place_with_no_time_passing() -> None:
    async def scene() -> tuple[float, int, float]:
        loop = asyncio.get_running_loop()
        before = loop.time()
        result = await asyncio.to_thread(lambda: 6 * 7)
        return before, result, loop.time()

    before, result, after = asyncio.run(
        scene(), loop_factory=lambda: VirtualLoop(LoopTime())
    )
    assert (result, after) == (42, before)


def test_a_thread_s_error_is_raised_where_it_is_awaited() -> None:
    def broken() -> None:
        raise ValueError("a made-up error")

    async def scene() -> None:
        await asyncio.to_thread(broken)

    with pytest.raises(ValueError, match="a made-up error"):
        asyncio.run(scene(), loop_factory=lambda: VirtualLoop(LoopTime()))


def test_a_refusal_in_a_callback_still_ends_the_loop() -> None:
    # asyncio registers a stream's socket from a callback, where an error is
    # only logged, so without its being raised again the sleep would just end.
    # The task beside it must still get its cancel as the loop shuts down.
    ended: list[str] = []

    async def beside() -> None:
        try:
            await asyncio.sleep(3600)
        finally:
            ended.append("beside")

    async def scene() -> None:
        asyncio.create_task(beside())
        ours, theirs = socket.socketpair()
        with ours, theirs:
            await asyncio.open_connection(sock=ours)
            await asyncio.sleep(30)

    with pytest.raises(OtherFileInSimulation):
        asyncio.run(scene(), loop_factory=lambda: VirtualLoop(LoopTime()))
    assert ended == ["beside"]


def test_a_refusal_caught_by_the_code_still_ends_the_loop() -> None:
    # The service catches every error in places, to log it and go on.
    async def scene() -> None:
        with contextlib.suppress(Exception):
            await asyncio.create_subprocess_exec("true")
        await asyncio.sleep(30)

    with pytest.raises(ProcessInSimulation):
        asyncio.run(scene(), loop_factory=lambda: VirtualLoop(LoopTime()))


def test_a_child_process_is_refused_before_it_starts(tmp_path: Path) -> None:
    marker = tmp_path / "ran"

    async def scene() -> None:
        await asyncio.create_subprocess_exec("touch", str(marker))

    with pytest.raises(ProcessInSimulation):
        asyncio.run(scene(), loop_factory=lambda: VirtualLoop(LoopTime()))
    assert not marker.exists()


def test_a_shell_is_refused_before_it_starts(tmp_path: Path) -> None:
    marker = tmp_path / "ran"

    async def scene() -> None:
        await asyncio.create_subprocess_shell(f"touch {marker}")

    with pytest.raises(ProcessInSimulation):
        asyncio.run(scene(), loop_factory=lambda: VirtualLoop(LoopTime()))
    assert not marker.exists()


def test_a_signal_is_handled_before_a_later_timer() -> None:
    # A signal arrives on the loop's wake-up pipe. The loop must handle it
    # at once, not jump to the next timer first.
    async def scene() -> float:
        loop = asyncio.get_running_loop()
        stopped = asyncio.Event()
        loop.add_signal_handler(signal.SIGUSR1, stopped.set)
        try:
            loop.call_later(10, os.kill, os.getpid(), signal.SIGUSR1)
            later = asyncio.create_task(asyncio.sleep(3600))
            await stopped.wait()
            later.cancel()
            return loop.time()
        finally:
            loop.remove_signal_handler(signal.SIGUSR1)

    assert asyncio.run(scene(), loop_factory=lambda: VirtualLoop(LoopTime())) == 10


def test_a_task_that_never_waits_on_a_timer_is_a_spin() -> None:
    # Bounded, so the test fails rather than hangs with no guard.
    async def spin() -> None:
        for _ in range(MOST_TURNS_AT_ONE_TIME * 2):
            await asyncio.sleep(0)

    with pytest.raises(Spin):
        asyncio.run(spin(), loop_factory=lambda: VirtualLoop(LoopTime()))


def test_many_turns_spread_over_time_are_no_spin() -> None:
    async def busy() -> None:
        for _ in range(3):
            for _ in range(MOST_TURNS_AT_ONE_TIME // 2):
                await asyncio.sleep(0)
            await asyncio.sleep(1)

    asyncio.run(busy(), loop_factory=lambda: VirtualLoop(LoopTime()))
