"""What the service has spent and started today, by UTC day, against its caps."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import COMPACTION, MODEL_RESPONSE
from lamplighter.ports import RUN_STARTED, Clock, Event, EventLog, Failure, utc_text

# How many events one read of the log gives while the tally catches up.
_PAGE = 1_000


@dataclass(frozen=True, slots=True)
class CapsReached:
    """Which daily caps today has reached, each with its value, or None.

    `micro_dollars` is the dollars cap, in millionths of a dollar, once
    today's spend is at or above it. `runs` is the runs cap once today's
    count of started runs is above it, so the run that is one too many
    sees it. A rehearsal's run is not counted, and is not held to it.
    `half_spent` says today's spend is at or above half of the dollars
    cap, which ends a rehearsal, so rehearsals never take the money of the
    day's real runs.
    """

    micro_dollars: int | None
    runs: int | None
    half_spent: bool


@dataclass(frozen=True, slots=True)
class DayCount:
    """What one UTC day spent, in millionths of a dollar, and what it started.

    `day` is the date counted, such as 2026-11-26. `unpriced` counts the
    model calls that had no price. They are in no sum, and are never
    counted as free.
    """

    day: str
    micro_dollars: int
    runs: int
    unpriced: int


NONE_REACHED = CapsReached(micro_dollars=None, runs=None, half_spent=False)


class DayTally:
    """A fold over events: today's cost of model calls, those with no price, and runs.

    The day is the UTC date of each event's time. An event of a newer day
    starts the count again, and one of an older day is left out, so the
    tally is today's whatever order the sessions' events come in.
    """

    __slots__ = ("_day", "_micro_dollars", "_runs", "_unpriced")

    def __init__(self) -> None:
        """Start with no day and nothing counted."""
        self._day = ""
        self._micro_dollars = 0
        self._runs = 0
        self._unpriced = 0

    def add(self, events: Sequence[Event]) -> None:
        """Count the events of today, or of a newer day, which becomes today."""
        for event in events:
            day = event.at[:10]
            if day < self._day:
                continue
            if day > self._day:
                self._day, self._micro_dollars, self._runs = day, 0, 0
                self._unpriced = 0
            # A compaction's summary is a model call, paid for like a reply.
            # A call with no price saves no cost at all.
            if event.type in (MODEL_RESPONSE, COMPACTION):
                cost = event.payload.get("cost_micro_dollars")
                if type(cost) is int:
                    self._micro_dollars += cost
                else:
                    self._unpriced += 1
            elif event.type == RUN_STARTED and event.payload.get("trigger") != "shadow":
                self._runs += 1

    def used(self, day: str) -> DayCount:
        """Give what `day`, a date such as 2026-11-26, has spent and started."""
        if day != self._day:
            return DayCount(day, 0, 0, 0)
        return DayCount(day, self._micro_dollars, self._runs, self._unpriced)

    def reached(self, day: str, micro_dollars: int, runs: int) -> CapsReached:
        """Say which of the caps are reached on `day`."""
        used = self.used(day)
        spent, started = used.micro_dollars, used.runs
        return CapsReached(
            micro_dollars=micro_dollars if spent >= micro_dollars else None,
            runs=runs if started > runs else None,
            # Doubled rather than halved, so an odd cap is not rounded.
            half_spent=2 * spent >= micro_dollars,
        )


class DailyCaps:
    """Today's caps, read from every session's events as they are saved.

    Each call reads the events saved since the last, so a pass of a run
    sees what every other run has spent until then. A `Failure` from the
    log is returned as it is, and the next call reads from where the last
    whole page ended.
    """

    __slots__ = ("_after", "_clock", "_log", "_micro_dollars", "_runs", "_tally")

    def __init__(
        self, log: EventLog, clock: Clock, daily_dollars: float, daily_runs: int
    ) -> None:
        """Count from the start of the log, at the first call."""
        self._log = log
        self._clock = clock
        self._micro_dollars = round(daily_dollars * 1_000_000)
        self._runs = daily_runs
        self._tally = DayTally()
        self._after = 0

    @property
    def caps(self) -> tuple[int, int]:
        """The caps: the dollars in millionths of a dollar, and the runs."""
        return self._micro_dollars, self._runs

    async def __call__(self) -> CapsReached | Failure:
        """Give the caps reached today, after counting the events saved since."""
        today = await self._caught_up()
        if isinstance(today, Failure):
            return today
        return self._tally.reached(today, self._micro_dollars, self._runs)

    async def used(self) -> DayCount | Failure:
        """Give today's spend, its count of runs and its calls with no price."""
        today = await self._caught_up()
        if isinstance(today, Failure):
            return today
        return self._tally.used(today)

    async def _caught_up(self) -> str | Failure:
        # Counts what was saved since the last call, and gives today's date.
        while True:
            events = await self._log.tail(self._after, _PAGE)
            if isinstance(events, Failure):
                return events
            if not events:
                break
            self._tally.add(events)
            self._after = events[-1].pos
        return utc_text(self._clock.now())[:10]


async def never_reached() -> CapsReached:
    """Give no cap reached, for a caller with no daily caps, such as a bench trial."""
    return NONE_REACHED
