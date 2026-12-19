"""When a job fires: the instants of its schedule in a range, worked out in its zone.

Every function here is pure. Instants are worked out in the jobs file's
named zone and given in UTC, which is how the run ledger keys them.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from lamplighter.ports import WEEKDAYS, ScheduledJob

# The most minutes a missing local time is moved on to find one that exists.
# No zone's clocks have jumped by more than three hours in one go, so a
# date with none of them, as Pacific/Apia's 30 December 2011, has no instant.
MOST_SKIPPED_MINUTES = 180
_MINUTE = timedelta(minutes=1)
_DAY = timedelta(days=1)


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
    job: ScheduledJob, zone: str, after: datetime, upto: datetime
) -> tuple[datetime, ...]:
    """Give every instant of the job with `after < t <= upto`, in UTC, oldest first.

    Each instant is given once, even when two times of the job land on it.
    A job that is not enabled still has its instants: whether they run is
    the tick's call.
    """
    if upto <= after:
        return ()
    if job.every_minutes is not None:
        found = _every(job.every_minutes, after, upto)
    elif job.once is not None:
        found = _once(job.once, ZoneInfo(zone))
    else:
        found = _times(job, ZoneInfo(zone), after, upto)
    return tuple(sorted({t for t in found if after < t <= upto}))


def next_after(job: ScheduledJob, zone: str, after: datetime) -> datetime | None:
    """Give the job's first instant after `after`, or None when it has no more.

    A job on times fires within a week and one every few minutes within a
    day, so only that far is looked at. A job once has its one instant.
    """
    if job.once is not None:
        found = _once(job.once, ZoneInfo(zone))
        return next((t for t in found if t > after), None)
    window = _DAY if job.every_minutes is not None else 8 * _DAY
    found = occurrences(job, zone, after, after + window)
    return found[0] if found else None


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
    job: ScheduledJob, zone: ZoneInfo, after: datetime, upto: datetime
) -> list[datetime]:
    # A day on each side, because a local date and its UTC instants can
    # differ by a day, and a missing time can move past midnight.
    day = after.astimezone(zone).date() - _DAY
    last = upto.astimezone(zone).date() + _DAY
    days = job.days or WEEKDAYS
    clock_times = [time.fromisoformat(text) for text in job.times or ()]
    found: list[datetime] = []
    while day <= last:
        if WEEKDAYS[day.weekday()] in days:
            for at in clock_times:
                instant = local_instant(day, at, zone)
                if instant is not None:
                    found.append(instant)
        day += _DAY
    return found
