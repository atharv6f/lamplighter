"""The simulated Mac's clock, and the world's true time, on the jumping loop's time."""

import asyncio
from datetime import UTC, datetime, timedelta

from tests.sim.loop import LoopTime

# A Saturday in March, so a two-day stretch in Pacific/Auckland crosses no
# change of daylight time and one in America/New_York crosses the one on
# 8 March.
START = datetime(2026, 3, 7, tzinfo=UTC)

# The longest wait between two readings of the wall clock in `sleep_until`.
# It is the Mac clock's own step, so a step of the wall wakes a sleeper here
# as late as it would there.
WALL_STEP_S = 15.0


class SimClock:
    """The Mac's clocks in a simulated stretch, built over the loop's time.

    The loop's time moves on every timer. On top of it, a sleep of the
    machine moves both the wall clock and the monotonic clock without
    moving the loop, so every timer fires late by the sleep, as on a Mac.
    A step of the wall clock moves only `now`.

    One `SimClock` lasts a whole stretch, as its `LoopTime` does, so a
    process started after a kill sees every earlier sleep and step.
    """

    def __init__(self, time: LoopTime) -> None:
        self._time = time
        self._slept = 0.0
        self._stepped = 0.0

    def monotonic(self) -> float:
        """Give the loop's time plus every sleep, as the Mac's clock counts sleep."""
        return self._time.seconds + self._slept

    def now(self) -> datetime:
        """Give the wall clock: the start, plus `monotonic`, plus every step."""
        return START + timedelta(seconds=self.monotonic() + self._stepped)

    async def sleep(self, seconds: float) -> None:
        """Wait on the loop, so a sleep of the machine makes it late."""
        await asyncio.sleep(seconds)

    async def sleep_until(self, when: datetime) -> None:
        """Wait in turns of at most WALL_STEP_S until the wall clock reaches `when`."""
        while True:
            left = (when - self.now()).total_seconds()
            if left <= 0:
                return
            await asyncio.sleep(min(WALL_STEP_S, left))

    def sleep_machine(self, seconds: float) -> None:
        """Sleep the machine for `seconds`. Every clock but the loop's sees it."""
        self._slept += seconds

    def step_wall(self, seconds: float) -> None:
        """Set the wall clock forward, or back for a negative number of seconds."""
        self._stepped += seconds


class TrueClock:
    """The world's true time, which no step of the Mac's wall moves. Satisfies Clock.

    Telegram's servers and you keep the true time, whatever the Mac's
    clock says: the start, plus the loop's time, plus every sleep of the
    Mac, which is `SimClock.monotonic`. Its waits are the Mac's, on the
    loop, since the outside world is played on the Mac's loop.
    """

    def __init__(self, mac: SimClock) -> None:
        """Keep the true time of the stretch whose Mac's clock is `mac`."""
        self._mac = mac

    def monotonic(self) -> float:
        """Give the true seconds since the start."""
        return self._mac.monotonic()

    def now(self) -> datetime:
        """Give the true time."""
        return START + timedelta(seconds=self._mac.monotonic())

    async def sleep(self, seconds: float) -> None:
        """Wait on the loop."""
        await self._mac.sleep(seconds)

    async def sleep_until(self, when: datetime) -> None:
        """Wait until the true time reaches `when`."""
        while (left := (when - self.now()).total_seconds()) > 0:
            await self._mac.sleep(left)
