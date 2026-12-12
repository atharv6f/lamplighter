"""The link's sweep: old request ids and ended long work, once each UTC day.

A client repeats an act with its request id after a lost answer, so each
id is kept long enough to outlast any client's retries. Ended long work is
kept long enough that `operation.get` finds it when you come back to it.
Both floors are the contract's: a day for each. The sweep keeps more, so a
client that slept through a day still finds them.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from lamplighter.ports import ActStore, Clock, Failure, OperationStore, utc_text

REQUESTS_KEPT = timedelta(hours=48)
ENDED_WORK_KEPT = timedelta(days=7)


@dataclass(frozen=True)
class SweepParts:
    """The stores the sweep removes from, and the clock it measures by."""

    acts: ActStore
    operations: OperationStore
    clock: Clock


async def sweep_link(parts: SweepParts) -> Failure | None:
    """Remove the acts and the ended work older than they are kept for."""
    now = parts.clock.now()
    dropped = await parts.acts.drop_before(utc_text(now - REQUESTS_KEPT))
    if isinstance(dropped, Failure):
        return dropped
    ended = await parts.operations.drop_ended_before(utc_text(now - ENDED_WORK_KEPT))
    if isinstance(ended, Failure):
        return ended
    return None


class LinkSweep:
    """Sweeps at the service's first tick, then at the first tick of each UTC day.

    A failed store ends the ticks, and with them the service, as anywhere
    else. A sweep a kill cut short runs whole at the next start.
    """

    def __init__(self, parts: SweepParts) -> None:
        """Sweep the stores of `parts`."""
        self._parts = parts
        self._swept_on: date | None = None

    async def __call__(self, at: float) -> Failure | None:
        """Sweep, unless today's sweep ran."""
        del at
        today = self._parts.clock.now().date()
        if self._swept_on == today:
            return None
        failed = await sweep_link(self._parts)
        if failed is None:
            self._swept_on = today
        return failed
