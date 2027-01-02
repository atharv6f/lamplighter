"""Times as your messages show them, in your zone: `9:45 AM` and `Nov 26, 9:45 PM`.

The app writes every time this way, so a notice and a message on the phone
read the same as its pages. What a model reads keeps its own 24-hour form.
"""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

# Written here and not taken from strftime, whose names follow the machine's
# own language.
_MONTHS = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
]


def clock_time(at: datetime, zone: ZoneInfo) -> str:
    """Give the time of day in the zone: `9:45 AM`."""
    local = at.astimezone(zone)
    half = "AM" if local.hour < 12 else "PM"
    # A clock of twelve hours has no 0: midnight and noon are both 12.
    return f"{local.hour % 12 or 12}:{local.minute:02} {half}"


def short_time(at: time) -> str:
    """Give a time you chose as you would say it: `6 PM`, or `8:30 AM`."""
    minutes = f":{at.minute:02}" if at.minute else ""
    return f"{at.hour % 12 or 12}{minutes} {'AM' if at.hour < 12 else 'PM'}"


def day_and_time(at: datetime, zone: ZoneInfo) -> str:
    """Give the day and the time in the zone: `Nov 26, 9:45 PM`."""
    local = at.astimezone(zone)
    return f"{_MONTHS[local.month - 1]} {local.day}, {clock_time(at, zone)}"


def time_seen_on(today: date, at: datetime, zone: ZoneInfo) -> str:
    """Give the time in the zone, with its day too when that is not `today`."""
    if at.astimezone(zone).date() == today:
        return clock_time(at, zone)
    return day_and_time(at, zone)
