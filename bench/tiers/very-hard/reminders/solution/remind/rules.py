"""When a reminder's rule makes it due, as instants in UTC."""

import calendar
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def falls_on(rule: dict, day: date) -> bool:
    kind = rule["kind"]
    if kind == "once":
        return day.isoformat() == rule["date"]
    if kind == "day":
        return True
    if kind == "week":
        return DAYS[day.weekday()] in rule["on"]
    # A day the month lacks means the month's last day.
    return day.day == min(rule["day"], calendar.monthrange(day.year, day.month)[1])


def instant(day: date, at: time, zone: ZoneInfo) -> datetime:
    # fold=0 picks the first of a time that happens twice, and moves a time
    # the clocks skip on by the length of the gap.
    return datetime.combine(day, at, tzinfo=zone).astimezone(timezone.utc)


def due_times(rule: dict, zone: ZoneInfo, after: datetime, until: datetime) -> list[datetime]:
    """Each instant the rule is due that is after AFTER and no later than UNTIL."""
    at = time.fromisoformat(rule["at"])
    found = []
    # A day either side, for a time moved past midnight by a gap.
    day = after.astimezone(zone).date() - timedelta(days=1)
    while day <= until.astimezone(zone).date() + timedelta(days=1):
        if falls_on(rule, day):
            when = instant(day, at, zone)
            if after < when <= until:
                found.append(when)
        day += timedelta(days=1)
    return found
