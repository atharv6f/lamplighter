"""A real clock run 500 times faster, for a trial session's tasks that wait together."""

import asyncio
import time
from datetime import UTC, datetime, timedelta

# The wall time a scaled clock starts at.
WALL = datetime(2026, 12, 5, 1, 0, 0, tzinfo=UTC)


class ScaledClock:
    """A clock whose seconds pass 500 times faster than real ones, for tasks at once.

    A fake clock that moves only when slept on would add up the sleeps of
    tasks that wait side by side, such as a session's chat and its faults.
    """

    SCALE = 500.0

    def __init__(self) -> None:
        self._began = time.monotonic()

    def monotonic(self) -> float:
        """Give the clock's seconds since it was made."""
        return (time.monotonic() - self._began) * self.SCALE

    def now(self) -> datetime:
        """Give the wall time: `WALL` and the clock's seconds."""
        return WALL + timedelta(seconds=self.monotonic())

    async def sleep(self, seconds: float) -> None:
        """Wait the scaled seconds."""
        await asyncio.sleep(seconds / self.SCALE)

    async def sleep_until(self, when: datetime) -> None:
        """Wait until the wall time."""
        await self.sleep((when - self.now()).total_seconds())
