"""What the service has spent and started today, against its caps.

The day is UTC's, or, when you ask, the one that turns at your own
midnight. Either way the count is worked out from the saved events whose
time falls in the day that holds now, so a change of the rule moves the
day's start and resets nothing.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from lamplighter.core.counted_runs import counts_as_a_run
from lamplighter.core.deleted_use import spent_before_delete
from lamplighter.core.event_types import (
    COMPACTION,
    MODEL_RESPONSE,
    SESSION_DELETED,
    SPEND_NOTED,
)
from lamplighter.core.held import Held
from lamplighter.core.log_tally import LogTally
from lamplighter.core.schedule import local_instant
from lamplighter.ports import RUN_STARTED, Clock, Event, EventLog, Failure, utc_text

_ONE_DAY = timedelta(days=1)


@dataclass(frozen=True, slots=True)
class CapsReached:
    """Which daily caps today has reached, each with its value, or None.

    A cap that is not set is never reached.

    `micro_dollars` is the dollars cap, in millionths of a dollar, once
    today's spend is at or above it. `runs` is the runs cap once today's
    count of started runs is above it, so the run that is one too many
    sees it. A rehearsal's run is not counted, and is not held to it.
    `half_spent` says today's spend is at or above half of the dollars
    cap, which ends a rehearsal, so rehearsals never take the money of the
    day's real runs. `zone` names the zone whose midnight starts the day.
    """

    micro_dollars: int | None
    runs: int | None
    half_spent: bool
    zone: str = "UTC"


@dataclass(frozen=True, slots=True)
class DayCount:
    """What one day spent, in millionths of a dollar, and what it started.

    `day` is the date counted, such as 2026-11-26, in `zone`, the zone
    whose midnight starts it. `unpriced` counts the model calls that had
    no price. They are in no sum, and are never counted as free.
    """

    day: str
    micro_dollars: int
    runs: int
    unpriced: int
    zone: str


@dataclass(frozen=True, slots=True)
class DayCaps:
    """The day's caps: dollars, in millionths of a dollar, and runs started.

    Each is None for no cap, which is what it is until you set one.
    """

    micro_dollars: int | None = None
    runs: int | None = None


NONE_REACHED = CapsReached(micro_dollars=None, runs=None, half_spent=False)


@dataclass(slots=True)
class _Count:
    """What one session spent and started today."""

    micro_dollars: int = 0
    runs: int = 0
    unpriced: int = 0

    def called(self, cost: object) -> None:
        # A call with no price saves no cost at all.
        if type(cost) is int:
            self.micro_dollars += cost
        else:
            self.unpriced += 1


def no_room_for_a_run(used: DayCount, caps: DayCaps, free: bool) -> bool:
    """Say whether a run that started now would be ended at once by a cap.

    `free` says it would ask only a model on this Mac, which costs nothing.
    """
    if caps.runs is not None and used.runs >= caps.runs:
        return True
    return not free and _at_least(used.micro_dollars, caps.micro_dollars)


class DayTally:
    """A fold over events: today's cost of model calls, those with no price, and runs.

    Spend the service notes outside a run counts as a run's does. A deleted
    chat's stays counted: its own events are gone from the log, so what it had
    spent is read from the event that says it was deleted.

    The day is the date of each event's time in `zone`. An event of a
    newer day starts the count again, and one of an older day is left
    out, so the tally is today's whatever order the sessions' events come
    in.
    """

    __slots__ = ("_day", "_sessions", "zone")

    def __init__(self, zone: ZoneInfo) -> None:
        """Start with no day and nothing counted, the days turning in `zone`."""
        self.zone = zone
        self._day = ""
        # Kept by session, so a deleted one's count can be put in the place of
        # what its own events said, and never beside it.
        self._sessions: dict[str, _Count] = {}

    def add(self, events: Sequence[Event]) -> None:
        """Count the events of today, or of a newer day, which becomes today."""
        for event in events:
            day = local_day(event.at, self.zone)
            if day < self._day:
                continue
            if day > self._day:
                self._day, self._sessions = day, {}
            if event.type == SESSION_DELETED:
                self._session_deleted(event)
                continue
            count = self._sessions.setdefault(event.session_id, _Count())
            # A compaction's summary is a model call, paid for like a reply.
            if event.type in (MODEL_RESPONSE, COMPACTION):
                count.called(event.payload.get("cost_micro_dollars"))
            elif event.type == RUN_STARTED and counts_as_a_run(event.payload):
                count.runs += 1
            elif event.type == SPEND_NOTED:
                # Work the service does outside a run, such as a test of your
                # memory, says what it spent and how many runs it stands for.
                count.called(event.payload.get("micro_dollars"))
                runs = event.payload.get("runs")
                count.runs += runs if type(runs) is int else 0

    def _session_deleted(self, event: Event) -> None:
        today = [
            spent
            for spent in spent_before_delete(event)
            if day_of(spent.at, self.zone) == self._day
        ]
        self._sessions[str(event.payload["session"])] = _Count(
            micro_dollars=sum(spent.micro_dollars for spent in today),
            runs=sum(spent.runs for spent in today),
            unpriced=sum(spent.unpriced for spent in today),
        )

    def used(self, day: str) -> DayCount:
        """Give what `day`, a date such as 2026-11-26, has spent and started."""
        zone = self.zone.key
        if day != self._day:
            return DayCount(day, 0, 0, 0, zone)
        counts = self._sessions.values()
        return DayCount(
            day=day,
            micro_dollars=sum(count.micro_dollars for count in counts),
            runs=sum(count.runs for count in counts),
            unpriced=sum(count.unpriced for count in counts),
            zone=zone,
        )

    def reached(self, day: str, caps: DayCaps) -> CapsReached:
        """Say which of the caps are reached on `day`."""
        used = self.used(day)
        spent, started = used.micro_dollars, used.runs
        dollars, runs = caps.micro_dollars, caps.runs
        return CapsReached(
            micro_dollars=dollars if _at_least(spent, dollars) else None,
            runs=runs if runs is not None and started > runs else None,
            # Doubled rather than halved, so an odd cap is not rounded.
            half_spent=_at_least(2 * spent, dollars),
            zone=self.zone.key,
        )


def _at_least(used: int, cap: int | None) -> bool:
    return cap is not None and used >= cap


def local_day(at: str, zone: ZoneInfo) -> str:
    """Give the date, such as 2026-11-26, that a saved time falls on in `zone`."""
    return datetime.fromisoformat(at).astimezone(zone).date().isoformat()


def day_of(at_ms: int, zone: ZoneInfo) -> str:
    """Give the date that a time in ms falls on in `zone`."""
    return datetime.fromtimestamp(at_ms / 1_000, zone).date().isoformat()


def next_midnight(day: str, zone: ZoneInfo) -> str:
    """Give the saved time of the first moment of the day after `day` in `zone`.

    A midnight the clocks jump over gives the first minute after it, and
    a date a zone skipped whole gives the next one it has.
    """
    after = date.fromisoformat(day) + _ONE_DAY
    instant = local_instant(after, time(0), zone)
    while instant is None:
        after += _ONE_DAY
        instant = local_instant(after, time(0), zone)
    return utc_text(instant)


class DailyCaps:
    """Today's caps, read from every session's events as they are saved.

    Each call reads the events saved since the last, so a pass of a run
    sees what every other run has spent until then. A `Failure` from the
    log is returned as it is, and the next call reads from where the last
    whole page ended.
    """

    __slots__ = ("_caps", "_clock", "_day_zone", "_log", "_tally", "_zone")

    def __init__(
        self,
        log: EventLog,
        clock: Clock,
        caps: Held[DayCaps],
        day_zone: Callable[[], ZoneInfo],
    ) -> None:
        """Count from the start of the log, at the first call.

        `caps` holds the caps, read at each call, so a change is taken up
        with no restart. `day_zone` gives the zone whose midnight starts
        the day now.
        """
        self._log = log
        self._clock = clock
        self._caps = caps
        self._day_zone = day_zone
        self._zone = day_zone()
        self._tally = LogTally(log, lambda: DayTally(self._zone))

    @property
    def caps(self) -> DayCaps:
        """The caps now."""
        return self._caps.get()

    async def __call__(self) -> CapsReached | Failure:
        """Give the caps reached today, after counting the events saved since."""
        tally = await self._caught_up()
        if isinstance(tally, Failure):
            return tally
        return tally.reached(self._today(), self._caps.get())

    async def used(self) -> DayCount | Failure:
        """Give today's spend, its count of runs and its calls with no price."""
        tally = await self._caught_up()
        if isinstance(tally, Failure):
            return tally
        return tally.used(self._today())

    async def _caught_up(self) -> DayTally | Failure:
        # A day that turns in another zone now is counted again from the
        # log's start: the events of the day that holds now are the same
        # whichever rule counted them before.
        zone = self._day_zone()
        if zone.key != self._zone.key:
            self._zone = zone
            self._tally = LogTally(self._log, lambda: DayTally(zone))
        return await self._tally.caught_up()

    def _today(self) -> str:
        return local_day(utc_text(self._clock.now()), self._zone)


async def never_reached() -> CapsReached:
    """Give no cap reached, for a caller with no daily caps, such as a bench trial."""
    return NONE_REACHED
