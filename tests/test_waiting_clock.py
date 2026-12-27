import asyncio
import time
from typing import Any
from unittest.mock import patch

from tests.fake_clock import START
from tests.waiting_clock import JumpingPastThreadsClock, WaitingClock, settle


def test_sleepers_wake_in_time_order_and_only_when_time_is_moved() -> None:
    async def scene() -> list[str]:
        clock = WaitingClock()
        woke: list[str] = []

        async def sleeper(name: str, seconds: float) -> None:
            await clock.sleep(seconds)
            woke.append(f"{name}@{clock.monotonic()}")

        tasks = [
            asyncio.create_task(sleeper("late", 5)),
            asyncio.create_task(sleeper("early", 2)),
        ]
        await settle()
        assert woke == []
        assert clock.sleepers == 2
        await clock.advance(1)
        assert woke == []
        await clock.advance(10)
        await asyncio.gather(*tasks)
        assert clock.monotonic() == 11
        return woke

    assert asyncio.run(scene()) == ["early@2.0", "late@5.0"]


def test_a_cancelled_sleeper_is_skipped_and_a_zero_sleep_returns() -> None:
    async def scene() -> None:
        clock = WaitingClock()
        task = asyncio.create_task(clock.sleep(3))
        await settle()
        task.cancel()
        await clock.advance(5)
        assert task.cancelled()
        await clock.sleep(0)
        assert clock.now() == START.replace(second=START.second + 5)

    asyncio.run(scene())


def test_the_clock_past_threads_does_not_jump_while_work_is_held() -> None:
    clock = JumpingPastThreadsClock()
    seen: list[float] = []

    async def scene() -> None:
        with clock.holding():
            sleeper = asyncio.ensure_future(clock.sleep(5))
            # Real time, in which a clock that jumps would have jumped often.
            await asyncio.sleep(0.05)
            seen.append(clock.seconds)
        await sleeper
        seen.append(clock.seconds)

    asyncio.run(scene())
    assert seen == [0.0, 5.0]


def test_the_clock_past_threads_waits_until_the_loop_is_told_of_the_end() -> None:
    clock = JumpingPastThreadsClock()

    async def body() -> float:
        loop = asyncio.get_running_loop()
        tell = loop.call_soon_threadsafe

        def tell_late(*args: Any, **kwargs: Any) -> asyncio.Handle:
            time.sleep(0.05)
            return tell(*args, **kwargs)

        limit = asyncio.create_task(clock.sleep(60))
        await asyncio.sleep(0)
        # As on a busy machine, where the thread is held as it says it is done.
        with patch.object(loop, "call_soon_threadsafe", tell_late):
            await asyncio.to_thread(time.sleep, 0.01)
        moved = clock.seconds
        limit.cancel()
        return moved

    assert asyncio.run(body()) == 0
