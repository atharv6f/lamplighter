"""The clock of the machine the agent runs on."""

import asyncio
import time
from datetime import UTC, datetime

# The longest one wait of `sleep_until` lasts before the clock is read again.
# Python's own timers stop while a Mac sleeps, so after a six hour sleep a
# wait of 15 seconds ends six hours late. Short steps bound that to 15 s.
STEP_S = 15.0


class SystemClock:
    """Reads the machine's own clock and waits in real time. Satisfies Clock.

    Its `monotonic` counts the time the Mac is asleep, because it reads
    CLOCK_MONOTONIC_RAW, which on macOS is the clock that keeps going.
    """

    def monotonic(self) -> float:
        """Give the seconds on a clock that keeps counting while a Mac sleeps."""
        # time.monotonic() stops while a Mac sleeps, so a deadline measured
        # with it would still look far away after the lid was shut for an hour.
        return time.clock_gettime(time.CLOCK_MONOTONIC_RAW)

    def now(self) -> datetime:
        """Give the time of day in UTC, as the Mac's clock has it."""
        return datetime.now(UTC)

    async def sleep(self, seconds: float) -> None:
        """Wait for the given number of seconds the Mac is awake."""
        await asyncio.sleep(seconds)

    async def sleep_until(self, when: datetime) -> None:
        """Wait in steps of at most 15 seconds until the wall clock reaches `when`."""
        while True:
            left = (when - self.now()).total_seconds()
            if left <= 0:
                return
            await asyncio.sleep(min(STEP_S, left))
