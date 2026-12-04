"""The Mac's clocks over a timer: how far each moved, and how late the timer fired.

The simulation's model of sleep says the wall clock, the service's
monotonic clock, `CLOCK_MONOTONIC` and `CLOCK_MONOTONIC_RAW` each count a
sleep, `time.monotonic` does not, and an asyncio timer fires late by the
sleep. A reading over a timer with no sleep shows each clock moves with
it; one over a lid close shows which count the sleep.
"""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.adapters import SystemClock

# The clocks read, by name: the wall clock as seconds since 1970, then the
# monotonic clocks.
type Clocks = dict[str, float]


@dataclass(frozen=True, slots=True)
class Reading:
    """How far each clock moved over a timer, and the timer's own wait.

    `waited` is what `time.monotonic` says the timer took, which is the
    loop's own clock: a timer that fires late by a sleep shows it here
    only if that clock counted the sleep.
    """

    moved: Clocks
    waited: float


def read_clocks() -> Clocks:
    """Read every clock once, in a fixed order."""
    return {
        "wall": time.time(),
        "service_monotonic": SystemClock().monotonic(),
        "time_monotonic": time.monotonic(),
        "clock_monotonic": time.clock_gettime(time.CLOCK_MONOTONIC),
        "clock_monotonic_raw": time.clock_gettime(time.CLOCK_MONOTONIC_RAW),
    }


async def over_a_timer(seconds: float, read: Callable[[], Clocks]) -> Reading:
    """Arm an asyncio timer for `seconds`, and read the clocks before and after."""
    loop = asyncio.get_running_loop()
    fired = loop.create_future()
    before, armed = read(), loop.time()
    loop.call_later(seconds, fired.set_result, None)
    await fired
    after = read()
    moved = {name: after[name] - before[name] for name in before}
    return Reading(moved, loop.time() - armed)


def clocks_wrong(reading: Reading, seconds: float, slack: float) -> list[str]:
    """Give a line for each clock, and the timer, off `seconds` by more than `slack`."""
    wrong = [
        f"{name} moved {moved:.1f} s"
        for name, moved in reading.moved.items()
        if abs(moved - seconds) > slack
    ]
    if abs(reading.waited - seconds) > slack:
        wrong.append(f"the timer fired after {reading.waited:.1f} s")
    return wrong
