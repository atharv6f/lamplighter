"""What code sees is wrong with the time of a reminder. Pure.

A reminder at the wrong time is worse than none, and it needs no yes that would
show it to you first. So the words that say when must be yours, or in what was
read, and the day must fit them.
"""

from datetime import date, timedelta

from lamplighter.core.asking_checks import Heard
from lamplighter.core.day_words import day_names, days_dated, days_named
from lamplighter.ports import JsonObject

SET_REMINDER = "set_reminder"
NO_WORDS = (
    "You gave a day and not the words that say when. Copy them from what the user"
    " wrote or what you read."
)


def wrong_moment(arguments: JsonObject, heard: Heard) -> str | None:
    """Give what is wrong with the reminder's day, for the model, or None."""
    day = _day_of(arguments)
    if day is None:
        # With no day it never rings, and one that is no day its tool refuses.
        return None
    words = str(arguments.get("their_words_for_when") or "").strip()
    plain = _plain(words)
    if not plain:
        return NO_WORDS
    if not any(plain in _plain(text) for text in heard.texts):
        return (
            f'"{words}" is in nothing the user said and nothing you read. Copy the'
            " words that say when as they stand there."
        )
    return _misfit(words, day, heard.today)


def _misfit(words: str, day: date, today: date) -> str | None:
    soon = {"today": today, "tonight": today, "tomorrow": today + timedelta(1)}
    for word, meant in soon.items():
        if word in _plain(words).split() and day != meant:
            return f"You gave {_named(day)}, and {word} is {_named(meant)}."
    said = days_named(words) | days_dated(words, today)
    if said and day.weekday() not in said:
        return f"{_named(day)} is not a {' or a '.join(day_names(said))}."
    return None


def _day_of(arguments: JsonObject) -> date | None:
    try:
        return date.fromisoformat(str(arguments.get("day")))
    except ValueError:
        return None


def _named(day: date) -> str:
    return f"{day:%A %-d %B}"


def _plain(text: str) -> str:
    # The same words, whatever their case, spaces, quotes and end.
    straight = text.replace("\N{RIGHT SINGLE QUOTATION MARK}", "'")
    return " ".join(straight.casefold().split()).strip(" .,!?\"'")
