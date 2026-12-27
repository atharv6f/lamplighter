"""What starts a job: at times of the day, every so many minutes, or once."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, cast

from lamplighter.ports.json_value import JsonObject, JsonValue

type Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

WEEKDAYS: tuple[Weekday, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MOST_STARTS = 8
# The fields a job's start is given by, in a form or a chat's call: one of
# the first three, and `days` with `times`.
START_FIELDS = ("times", "every_minutes", "once", "days")
_TIME = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
# The years 2000 to 2999. A year at either end of what Python's dates hold
# would put the instant outside them in some zones, and a tick would raise.
_ONCE = re.compile(r"2[0-9]{3}-[0-9]{2}-[0-9]{2} ([01][0-9]|2[0-3]):[0-5][0-9]")
_DATE = re.compile(r"2[0-9]{3}-[0-9]{2}-[0-9]{2}")

_WRONG_TIMES = "times must be a list of 1 to 24 different times HH:MM, 00:00 to 23:59"
_WRONG_DAYS = (
    "days must be a list of 1 to 7 different days of mon, tue, wed, thu, fri, sat, sun"
)
_WRONG_ONCE = "once must be a local time YYYY-MM-DD HH:MM, in the years 2000 to 2999"
_WRONG_START = "a start must be a kind and its fields: times and days, minutes, or at"


@dataclass(frozen=True, slots=True)
class AtTimes:
    """Local times of the day, sorted, on the days given, in the order of the week."""

    times: tuple[str, ...]
    days: tuple[Weekday, ...] = WEEKDAYS


@dataclass(frozen=True, slots=True)
class Every:
    """Every so many minutes, counted from midnight UTC."""

    minutes: int


@dataclass(frozen=True, slots=True)
class Once:
    """One local time, as `YYYY-MM-DD HH:MM`."""

    at: str


type Start = AtTimes | Every | Once


def start_fields(start: Start) -> JsonObject:
    """Give a start as the JSON object a saved job holds: its kind and its fields."""
    match start:
        case AtTimes(times, days):
            return {"kind": "times", "times": list(times), "days": list(days)}
        case Every(minutes):
            return {"kind": "every", "minutes": minutes}
        case Once(at):
            return {"kind": "once", "at": at}


def start_from_fields(value: object) -> Start | str:
    """Give the start a saved job's JSON object holds, or what is wrong in it."""
    if not isinstance(value, dict):
        return _WRONG_START
    fields = cast(Mapping[str, object], value)
    match fields.get("kind"):
        case "times" if set(fields) == {"kind", "times", "days"}:
            return _at_times(fields["times"], fields["days"])
        case "every" if set(fields) == {"kind", "minutes"}:
            return _every(fields["minutes"])
        case "once" if set(fields) == {"kind", "at"}:
            return _once(fields["at"])
        case _:
            return _WRONG_START


def start_asked(given: Mapping[str, JsonValue]) -> JsonObject | str:
    """Give a saved job's start for the start fields given, or why it is none.

    Exactly one of `times`, `every_minutes` and `once` is given. Times with
    no days are on every day. The values are checked when the job is read.
    """
    forms = [form for form in ("times", "every_minutes", "once") if form in given]
    if len(forms) != 1:
        return cannot_be_so("exactly one of times, every_minutes and once must be set")
    if "days" in given and forms != ["times"]:
        return cannot_be_so("days is only allowed with times")
    if forms == ["times"]:
        days = given.get("days", list(WEEKDAYS))
        return {"kind": "times", "times": given["times"], "days": days}
    if forms == ["once"]:
        return {"kind": "once", "at": given["once"]}
    return {"kind": "every", "minutes": given["every_minutes"]}


def cannot_be_so(what: str) -> str:
    """Give the sentence that says why no job can be as it is given."""
    return f"The job can't be so: {what}."


def is_date(value: object) -> bool:
    """Say whether a value is a day written `YYYY-MM-DD`, in the years 2000 to 2999."""
    return isinstance(value, str) and _is_real(value, _DATE, "%Y-%m-%d")


def _at_times(times: object, days: object) -> AtTimes | str:
    if not isinstance(times, list) or not isinstance(days, list):
        return _WRONG_DAYS if isinstance(times, list) else _WRONG_TIMES
    clock = cast(list[object], times)
    if not _is_set_of(clock, 24) or not all(
        isinstance(at, str) and _TIME.fullmatch(at) for at in clock
    ):
        return _WRONG_TIMES
    named = cast(list[object], days)
    if not _is_set_of(named, 7) or not all(day in WEEKDAYS for day in named):
        return _WRONG_DAYS
    return AtTimes(
        tuple(sorted(cast(list[str], clock))),
        tuple(day for day in WEEKDAYS if day in named),
    )


def _is_set_of(items: list[object], most: int) -> bool:
    # Compared as they print, since a list inside the list has no hash.
    return 1 <= len(items) <= most and len(set(map(repr, items))) == len(items)


def _every(minutes: object) -> Every | str:
    # A JSON true reads as Python's True, which is an int too.
    if type(minutes) is not int or not 5 <= minutes <= 1440:
        return "every_minutes must be a whole number from 5 to 1440"
    return "every_minutes must divide 1440" if 1440 % minutes else Every(minutes)


def _once(at: object) -> Once | str:
    if isinstance(at, str) and _is_real(at, _ONCE, "%Y-%m-%d %H:%M"):
        return Once(at)
    return _WRONG_ONCE


def _is_real(text: str, form: re.Pattern[str], reads_as: str) -> bool:
    if not form.fullmatch(text):
        return False
    try:
        datetime.strptime(text, reads_as)
    except ValueError:
        return False
    return True
