"""When a reminder's rule makes it due, as wall-clock times in its zone."""

from datetime import date, datetime, time, timedelta

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def falls_on(rule: dict, day: date) -> bool:
    kind = rule["kind"]
    if kind == "once":
        return day.isoformat() == rule["date"]
    if kind == "day":
        return True
    if kind == "week":
        return DAYS[day.weekday()] in rule["on"]
    return day.day == rule["day"]


def due_times(rule: dict, after: datetime, until: datetime) -> list[datetime]:
    """Each wall-clock time the rule is due that is after AFTER and no later than UNTIL."""
    at = time.fromisoformat(rule["at"])
    found = []
    day = after.date()
    while day <= until.date():
        if falls_on(rule, day):
            when = datetime.combine(day, at)
            if after < when <= until:
                found.append(when)
        day += timedelta(days=1)
    return found
