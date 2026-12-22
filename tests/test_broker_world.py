"""The broker tests' clock waits for the store work its loop gave to threads."""

import asyncio
import threading
from pathlib import Path

from tests.broker_world import World


def test_the_clock_lets_no_time_pass_while_a_thread_has_work(tmp_path: Path) -> None:
    world = World(tmp_path, None)
    gate = threading.Event()

    async def scenario() -> list[bool]:
        working = asyncio.ensure_future(asyncio.to_thread(gate.wait))
        sleeping = asyncio.ensure_future(world.clock.sleep(0.1))
        # Real time, in which a sleep that did not wait would have ended.
        await asyncio.sleep(0.05)
        seen = [sleeping.done()]
        gate.set()
        await working
        # Bounded, so a count that never drops fails here and does not hang.
        await asyncio.wait_for(sleeping, 5)
        return [*seen, sleeping.done()]

    assert world.run(scenario()) == [False, True]
    assert world.clock.slept == [0.1]
