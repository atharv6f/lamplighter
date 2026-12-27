"""The days a text names, and what is wrong with them. Pure.

A model that moves a date from one text to another gets its weekday wrong now
and then, and you would only notice at the door. Code can work out a weekday
and look for where a day came from, so it does both. English day and month
names are read, and a text in another language names no day here.
"""

import re
from collections.abc import Iterable
from datetime import date, timedelta

_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)
# The short forms people write. "Sat", "Sun" and "Wed" are words of their own
# in lower case, so a short form counts only with its first letter large.
_DAY = r"(?P<day>(?i:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|{short})"
_SHORT_DAY = r"(?:Mon|Tues?|Wed|Thu(?:rs?)?|Fri|Sat|Sun)\b\.?"
_MONTH = (
    r"(?P<month>January|February|March|April|May|June|July|August|September"
    r"|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\b\.?"
)
_NUMBER = r"(?P<number>\d{1,2})(?:st|nd|rd|th)?\b"
_YEAR = r"(?:,?\s+(?P<year>20\d\d)\b)?"
_DAY_NAME = re.compile(rf"\b{_DAY.format(short=_SHORT_DAY)}s?\b")
_DATE_FORMS = (
    re.compile(rf"\b{_NUMBER}\s+(?:of\s+)?{_MONTH}{_YEAR}"),
    re.compile(rf"\b{_MONTH}\s+(?:the\s+)?{_NUMBER}{_YEAR}"),
)
# A weekday right before a date, as in "Friday, 16 July" or "Friday the 16th of July".
_JOINED = r"\s*,?\s*(?:the\s+)?"
_DAY_AND_DATE = tuple(
    re.compile(rf"\b{_DAY.format(short=_SHORT_DAY)}{_JOINED}{form.pattern[2:]}")
    for form in _DATE_FORMS
)
# "Today, Monday 28 December" and "tomorrow (Mon)". A day with neither a date nor
# brackets may be one more choice, as in "today, Monday or Tuesday".
_SOON = r"\b(?P<soon>(?i:today|tomorrow))\s*"
_SOON_AND_DATE = tuple(
    re.compile(
        rf"{_SOON}[,(:]?\s*(?:{_DAY.format(short=_SHORT_DAY)}{_JOINED})?{form.pattern[2:]}"
    )
    for form in _DATE_FORMS
)
_SOON_AND_DAY = re.compile(rf"{_SOON}\(\s*{_DAY.format(short=_SHORT_DAY)}")
# A little over half a year, so each date with no year has one near today.
_NEAR = timedelta(190)
_ISO_DATE = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)")


def wrong_weekdays(text: str, today: date) -> tuple[str, ...]:
    """Give a line for each date in the text whose weekday is not its own.

    A date with no year is taken as the one within about half a year of today,
    so a day of last month and one of next year are both read as meant.
    """
    wrong: list[str] = []
    for form in _DAY_AND_DATE:
        for found in form.finditer(text):
            meant = _dates_of(found, today)
            if meant and _day_number(found["day"]) not in {d.weekday() for d in meant}:
                next_one = max(meant)
                wrong.append(
                    f"{found[0].strip(' .,')} is a {_name(next_one.weekday())}"
                )
    return tuple(dict.fromkeys(wrong))


def wrong_soon(text: str, today: date) -> tuple[str, ...]:
    """Give a line for each "today" and "tomorrow" that stands with another day."""
    days = {"today": today, "tomorrow": today + timedelta(1)}
    wrong: list[str] = []
    for form in _SOON_AND_DATE:
        for found in form.finditer(text):
            soon = days[found["soon"].lower()]
            if soon not in _dates_of(found, today):
                wrong.append(_soon_line(found["soon"], soon))
    for found in _SOON_AND_DAY.finditer(text):
        soon = days[found["soon"].lower()]
        if soon.weekday() != _day_number(found["day"]):
            wrong.append(_soon_line(found["soon"], soon))
    return tuple(dict.fromkeys(wrong))


def days_named(text: str) -> frozenset[int]:
    """Give the weekdays the text names, 0 for Monday."""
    return frozenset(_day_number(found["day"]) for found in _DAY_NAME.finditer(text))


def days_dated(text: str, today: date) -> frozenset[int]:
    """Give the weekdays of the dates the text holds, written out or as 2027-07-16."""
    dates = list(_iso_dates(text))
    for form in _DATE_FORMS:
        for found in form.finditer(text):
            dates += _dates_of(found, today)
    return frozenset(each.weekday() for each in dates)


def days_from_nowhere(
    text: str, sources: Iterable[str], today: date
) -> tuple[str, ...]:
    """Give the weekdays the text names that no source holds, in the week's order.

    A date in a source stands for its weekday, and so does one in the text,
    whose own weekday `wrong_weekdays` checks. Today and tomorrow are known
    without one.
    """
    left = days_named(text) - days_dated(text, today)
    left -= {today.weekday(), (today + timedelta(1)).weekday()}
    for source in sources:
        if not left:
            break
        left -= days_named(source) | days_dated(source, today)
    return tuple(_name(day) for day in sorted(left))


def day_names(days: Iterable[int]) -> tuple[str, ...]:
    """Give the names of weekdays, in the week's order."""
    return tuple(_name(day) for day in sorted(days))


def _name(day: int) -> str:
    return _DAYS[day].capitalize()


def _soon_line(soon: str, day: date) -> str:
    month = _MONTHS[day.month - 1].capitalize()
    return f"{soon.capitalize()} is {_name(day.weekday())} {day.day} {month}"


def _day_number(word: str) -> int:
    start = word[:3].lower()
    return next(place for place, day in enumerate(_DAYS) if day.startswith(start))


def _iso_dates(text: str) -> Iterable[date]:
    for year, month, number in _ISO_DATE.findall(text):
        found = _date(int(year), int(month), int(number))
        if found is not None:
            yield found


def _dates_of(found: re.Match[str], today: date) -> list[date]:
    # The date itself, or with no year the one near today, or both of two.
    start = found["month"][:3].lower()
    month = next(n for n, name in enumerate(_MONTHS, 1) if name.startswith(start))
    number = int(found["number"])
    if found["year"] is not None:
        meant = _date(int(found["year"]), month, number)
        return [] if meant is None else [meant]
    dates = [_date(today.year + years, month, number) for years in (-1, 0, 1)]
    return [each for each in dates if each is not None and abs(each - today) < _NEAR]


def _date(year: int, month: int, number: int) -> date | None:
    try:
        return date(year, month, number)
    except ValueError:
        return None
