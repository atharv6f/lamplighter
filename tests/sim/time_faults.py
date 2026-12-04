"""The plan's faults of time: a sleep of the Mac and a step of its wall clock.

Each is played once, at its true time, whether the service is up then or
down: the Mac sleeps, and its clock is set, either way. A sleep moves
the Mac's clocks by its length and not the loop, so every timer armed
before it fires late by the sleep. A step moves the wall clock alone.
What is played outlives every process, as the world does.
"""

from collections import deque
from collections.abc import Sequence

from tests.faults.plan import Fault
from tests.sim.clock import SimClock


def last_wake(faults: Sequence[Fault]) -> float:
    """Give the true seconds at which the Mac wakes from the plan's last sleep, or 0.

    A sleep due while the Mac sleeps begins at the wake, as it is played,
    so sleeps that overlap follow one another.
    """
    awake_at = 0.0
    for fault in sorted(faults, key=lambda fault: fault.at):
        if fault.kind == "sleep":
            assert fault.size is not None, fault
            awake_at = max(fault.at, awake_at) + fault.size
    return awake_at


class TimeFaults:
    """The sleeps and steps of a plan, each played once, in the order of their times."""

    def __init__(self, faults: Sequence[Fault]) -> None:
        """Keep the sleeps and steps of `faults`, to be played."""
        timed = [fault for fault in faults if fault.kind in ("sleep", "step")]
        self._left = deque(sorted(timed, key=lambda fault: fault.at))

    def next_at(self) -> float | None:
        """Give the true seconds of the next fault to play, or None if none is left."""
        return self._left[0].at if self._left else None

    def play_due(self, clock: SimClock) -> None:
        """Play every fault whose time has come on `clock`'s true seconds."""
        # A sleep moves the clock on, so a fault due within it is played
        # at the wake, as the Mac's clock is set once it is awake again.
        while self._left and self._left[0].at <= clock.monotonic():
            fault = self._left.popleft()
            assert fault.size is not None, fault
            if fault.kind == "sleep":
                clock.sleep_machine(fault.size)
            else:
                clock.step_wall(fault.size)

    async def play(self, clock: SimClock) -> None:
        """Play each fault at its time, while the process this runs in lives."""
        while (at := self.next_at()) is not None:
            # The monotonic clock counts the true seconds the faults are on.
            await clock.sleep(max(0.0, at - clock.monotonic()))
            self.play_due(clock)
