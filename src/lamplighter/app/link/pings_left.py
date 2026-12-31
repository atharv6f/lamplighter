"""The heartbeat pings in a period, counted from their schedule, as what left.

Each start that pings saved when it began and how often it pings. Its
stretch ends where the next start says the process before was last alive,
or, for the newest, at `alive_now`. A ping goes out at the stretch's start
and every `every_s` seconds after, so the pings in a period are counted
from that, one entry per stretch, at the first ping in the period.
"""

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import ceil

from lamplighter.app.link.outward_left import Left, logged_at
from lamplighter.core.event_types import PINGS_BEGAN
from lamplighter.ports import Event, utc_text
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_records import OutwardEntry


@dataclass(frozen=True)
class _Stretch:
    began: Event
    ends: datetime


def pings_left(
    events: Iterable[Event], start: str, end: str, alive_now: datetime | None
) -> Iterator[Left]:
    """Give the pings from `start` up to `end`, one entry for each stretch.

    `alive_now` is when the newest process was last alive: now while the
    service runs, its last heartbeat while it is off, or None with none.
    """
    window = (datetime.fromisoformat(start), datetime.fromisoformat(end))
    for stretch in _stretches([e for e in events if e.type == PINGS_BEGAN], alive_now):
        found = _counted(stretch, window)
        if found is not None:
            yield found


def _stretches(
    began: Sequence[Event], alive_now: datetime | None
) -> Iterator[_Stretch]:
    for place, event in enumerate(began):
        after = began[place + 1] if place + 1 < len(began) else None
        yield _Stretch(event, _end_of(event, after, alive_now))


def _end_of(began: Event, after: Event | None, alive_now: datetime | None) -> datetime:
    # A process that never wrote its heartbeat pinged at most once, at
    # its start, so its stretch ends where it began.
    start = datetime.fromisoformat(began.at)
    if after is None:
        last = alive_now
    else:
        alive = after.payload.get("alive_before")
        last = datetime.fromisoformat(alive) if isinstance(alive, str) else None
    return start if last is None or last < start else last


def _counted(stretch: _Stretch, window: tuple[datetime, datetime]) -> Left | None:
    began = stretch.began
    every = timedelta(seconds=_whole(began.payload["every_s"]))
    first_ping = datetime.fromisoformat(began.at)
    # The first ping at or after the window's start, and the last one up
    # to the stretch's end and before the window's end.
    skipped = max(0, ceil((window[0] - first_ping) / every))
    first = first_ping + skipped * every
    last = min(stretch.ends, window[1] - timedelta(microseconds=1))
    if first > last:
        return None
    entry = OutwardEntry(
        at=utc_text(first),
        outward_kind="heartbeat",
        to=str(began.payload["to"]),
        changes=False,
        session=began.session_id,
        step=began.event_id,
        count=(last - first) // every + 1,
    )
    return Left((entry.at, logged_at(began)[1]), entry)


def _whole(value: JsonValue) -> int:
    if not isinstance(value, int):
        raise ValueError("pings_began has no whole every_s")
    return value
