"""When a job was due, worked out minute by minute from the words of its schedule.

This is a second route to the answer of the scheduler's `occurrences`, so a
test can check one against the other. It shares no code with it: the
scheduler goes from each local time to an instant, and this walks every
whole minute of the range in UTC and asks of each whether it is a time of
the job.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from lamplighter.ports import (
    WEEKDAYS,
    AtTimes,
    Every,
    Once,
    OnEmail,
    ScheduledJob,
    Start,
)

_MINUTE = timedelta(minutes=1)


def due_times(
    job: ScheduledJob, after: datetime, upto: datetime
) -> tuple[datetime, ...]:
    """Give every instant `t` of the job with `after < t <= upto`, in UTC, in order.

    A minute of an every-n-minutes start is kept when its distance from midnight
    UTC of its own UTC date is a whole multiple of n. A minute of a
    start at times or once is kept when it is the first instant of a listed local time
    on a listed day, or, when the clocks jumped over that time, the first
    minute after the jump.
    """
    local = ZoneInfo(job.zone)
    minute = _first_whole_minute_after(after.astimezone(UTC))
    found: list[datetime] = []
    while minute <= upto:
        if any(_is_due(start, local, minute) for start in job.starts):
            found.append(minute)
        minute += _MINUTE
    return tuple(found)


def _first_whole_minute_after(instant: datetime) -> datetime:
    whole = instant.replace(second=0, microsecond=0)
    return whole + _MINUTE


def _is_due(start: Start, zone: ZoneInfo, minute: datetime) -> bool:
    match start:
        case Every(minutes):
            return (minute.hour * 60 + minute.minute) % minutes == 0
        case Once(at):
            on = datetime.strptime(at, "%Y-%m-%d %H:%M")
            return _lands_on(minute, zone, on.date(), on.time())
        case OnEmail():
            return False
        case AtTimes(times, days):
            return any(
                WEEKDAYS[day.weekday()] in days
                and _lands_on(minute, zone, day, time.fromisoformat(text))
                for text in times
                for day in _local_dates(minute, zone)
            )


def _local_dates(minute: datetime, zone: ZoneInfo) -> tuple[date, ...]:
    # The local date of this minute and of the minute before: a jump over
    # midnight puts the listed time on the day before.
    now = minute.astimezone(zone).date()
    before = (minute - _MINUTE).astimezone(zone).date()
    return (now,) if now == before else (before, now)


def _lands_on(minute: datetime, zone: ZoneInfo, day: date, at: time) -> bool:
    wall = datetime.combine(day, at)
    here = minute.astimezone(zone)
    if here.replace(tzinfo=None) == wall:
        # When the clocks go back a local time happens twice: the first is kept.
        return here.fold == 0
    # The time did not happen when the wall clock went from before it, one
    # minute ago, to past it now.
    previous = (minute - _MINUTE).astimezone(zone).replace(tzinfo=None)
    return previous < wall < here.replace(tzinfo=None)
