"""When a job fires: the instants of its schedule in a range, worked out in its zone.

Every function here is pure. Instants are worked out in the job's own
zone and given in UTC, which is how the run ledger keys them.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from lamplighter.core.job_state import ends_at, goes_on_at
from lamplighter.ports import (
    WEEKDAYS,
    AtTimes,
    Every,
    Once,
    OnEmail,
    ScheduledJob,
    Start,
)

# The most minutes a missing local time is moved on to find one that exists.
# No zone's clocks have jumped by more than three hours in one go, so a
# date with none of them, as Pacific/Apia's 30 December 2011, has no instant.
MOST_SKIPPED_MINUTES = 180
_MINUTE = timedelta(minutes=1)
_DAY = timedelta(days=1)
# A span leaves out its start and takes its end, so a moment that is to be
# in it, or out of it, moves by the least there is.
_TICK = timedelta(microseconds=1)
# Later than any time a job may hold.
_FAR_AWAY = datetime(3001, 1, 1, tzinfo=UTC)


def local_instant(day: date, at: time, zone: ZoneInfo) -> datetime | None:
    """Give the UTC instant of a local time, or None when the date has none near it.

    A local time that happens twice gives the first of the two. One that
    does not happen, because the clocks jumped over it, gives the next
    minute that does.
    """
    wall = datetime.combine(day, at)
    for _ in range(MOST_SKIPPED_MINUTES + 1):
        instant = wall.replace(tzinfo=zone, fold=0).astimezone(UTC)
        if instant.astimezone(zone).replace(tzinfo=None) == wall:
            return instant
        wall += _MINUTE
    return None


def occurrences(
    job: ScheduledJob, after: datetime, upto: datetime
) -> tuple[datetime, ...]:
    """Give every instant the job is due at with `after < t <= upto`, oldest first.

    They are in UTC, and those of all its starts. Each is given once, also
    when two starts land on it. A job is due at no time once it has ended or
    while it is paused.
    """
    span = _span_when_on(job, after, upto)
    if span is None:
        return ()
    after, upto = span
    zone = ZoneInfo(job.zone)
    found: set[datetime] = set()
    for start in job.starts:
        found.update(_instants(start, zone, after, upto))
    return tuple(sorted(t for t in found if after < t <= upto))


def next_after(job: ScheduledJob, after: datetime) -> datetime | None:
    """Give the first instant after `after` that the job is due at, or None.

    A start at times of the day comes within a week and one every few
    minutes within a day, so only that far is looked at. A start that is once
    has its one instant. New email comes at no known time, so a job that only
    it starts has none.
    """
    span = _span_when_on(job, after, _FAR_AWAY)
    if span is None:
        return None
    after, upto = span
    zone = ZoneInfo(job.zone)
    firsts = [_first(start, zone, after) for start in job.starts]
    return min((t for t in firsts if t is not None and t <= upto), default=None)


def _first(start: Start, zone: ZoneInfo, after: datetime) -> datetime | None:
    window = _DAY if isinstance(start, Every) else 8 * _DAY
    found = _instants(start, zone, after, after + window)
    return min((t for t in found if t > after), default=None)


def _span_when_on(
    job: ScheduledJob, after: datetime, upto: datetime
) -> tuple[datetime, datetime] | None:
    # The part of the span in which the job is neither paused nor over.
    if job.ended_at is not None:
        return None
    goes_on, ends = goes_on_at(job), ends_at(job)
    if job.paused_at is not None:
        if goes_on is None:
            return None
        after = max(after, goes_on - _TICK)
    if ends is not None:
        upto = min(upto, ends - _TICK)
    return (after, upto) if after < upto else None


def _instants(
    start: Start, zone: ZoneInfo, after: datetime, upto: datetime
) -> list[datetime]:
    match start:
        case AtTimes():
            return _times(start, zone, after, upto)
        case Every(minutes):
            return _every(minutes, after, upto)
        case Once(at):
            return _once(at, zone)
        case OnEmail():
            # It has no time of its own: `mail_starts` says when it fires.
            return []


# How a key writes its instant, in UTC.
KEY_TIME = "%Y-%m-%dT%H:%M:%SZ"


def occurrence_key(job_id: str, instant: datetime) -> str:
    """Give the key of one occurrence, such as morning-notes@2026-11-29T18:30:00Z."""
    return f"{job_id}@{instant.astimezone(UTC).strftime(KEY_TIME)}"


def _every(minutes: int, after: datetime, upto: datetime) -> list[datetime]:
    # Counted from midnight UTC, so a change of the clocks never moves it.
    step = timedelta(minutes=minutes)
    midnight = datetime.combine(after.astimezone(UTC).date(), time(0), tzinfo=UTC)
    instant = midnight + ((after - midnight) // step + 1) * step
    found: list[datetime] = []
    while instant <= upto:
        found.append(instant)
        instant += step
    return found


def _once(text: str, zone: ZoneInfo) -> list[datetime]:
    local = datetime.fromisoformat(text)
    instant = local_instant(local.date(), local.time(), zone)
    return [] if instant is None else [instant]


def _times(
    start: AtTimes, zone: ZoneInfo, after: datetime, upto: datetime
) -> list[datetime]:
    # A day on each side, because a local date and its UTC instants can
    # differ by a day, and a missing time can move past midnight.
    day = after.astimezone(zone).date() - _DAY
    last = upto.astimezone(zone).date() + _DAY
    clock_times = [time.fromisoformat(text) for text in start.times]
    found: list[datetime] = []
    while day <= last:
        if WEEKDAYS[day.weekday()] in start.days:
            for at in clock_times:
                instant = local_instant(day, at, zone)
                if instant is not None:
                    found.append(instant)
        day += _DAY
    return found
