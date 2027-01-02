"""The sentence a check is shown as, in pieces, each with the field it came from. Pure.

Example: "Reads email from Rosa until January 30. Tells you about the lease, right
away." The app shows a piece with a field as one you can press to change it.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, time
from typing import Literal

from lamplighter.core.shown_time import short_time
from lamplighter.ports import (
    WEEKDAYS,
    AtTimes,
    Every,
    JsonValue,
    NightRule,
    ScheduledJob,
    Start,
    Topic,
    Until,
    Watch,
    Watched,
    from_stored,
    name_of_account,
)

type WatchField = Literal[
    "looks_at", "looks_when", "tells", "when", "until", "at_night"
]

_MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
_DAYS = {
    "mon": "Monday",
    "tue": "Tuesday",
    "wed": "Wednesday",
    "thu": "Thursday",
    "fri": "Friday",
    "sat": "Saturday",
    "sun": "Sunday",
}
_NIGHT: dict[NightRule, str] = {
    "due_next_day": "only if it's due the next day",
    "anything": "the same as in the day",
    "nothing": "nothing until 7 AM",
}


@dataclass(frozen=True, slots=True)
class WatchPiece:
    """A few words of the sentence. `field` is what they show, None for the rest.

    `address` is the real address behind the name of a sender or a page.
    """

    text: str
    field: WatchField | None = None
    address: str | None = None


@dataclass(frozen=True, slots=True)
class WatchRow:
    """A line under the sentence: a page's address, a further topic, or the night."""

    label: WatchPiece
    value: WatchPiece


@dataclass(frozen=True, slots=True)
class WatchWords:
    """All the words that a check's card shows."""

    sentence: tuple[WatchPiece, ...]
    rows: tuple[WatchRow, ...]

    @property
    def text(self) -> str:
        """The sentence and its lines as plain text, for a place with no card."""
        said = "".join(piece.text for piece in self.sentence)
        rows = [f"{row.label.text}: {row.value.text}." for row in self.rows]
        return " ".join((said, *rows))


def watch_words(
    job: ScheduledJob, connected: Mapping[str, Sequence[str]], today: date
) -> WatchWords:
    """Give the words of a job that is a check. `today` says if a date needs its year.

    `connected` holds the tools of each account connected now, by its name.
    """
    watch = job.watch
    if watch is None:
        raise ValueError("only a check has these words")
    sentence = [*_looks(watch, job.starts, connected), *_until(job.until, today)]
    sentence += [WatchPiece(". "), *_tells(watch), WatchPiece(".")]
    rows = _pages(watch)
    rows += [
        WatchRow(WatchPiece(_capital(topic.about), "tells"), _when(topic))
        for topic in watch.tells[1:]
    ]
    night = WatchPiece(_NIGHT[watch.at_night], "at_night")
    rows.append(WatchRow(WatchPiece("At night"), night))
    return WatchWords(tuple(sentence), tuple(rows))


def words_from_json(saved: JsonValue) -> WatchWords:
    """Give the words back from their plain form, as a question was saved with."""
    return from_stored(WatchWords, saved)


def looks_at_words(watch: Watch) -> str:
    """Give what a check looks at as a few words, such as "email from Rosa"."""
    if watch.is_wide:
        return "your new email"
    names = "".join(piece.text for piece in _names(watch.looks_at))
    return names if watch.account is None else f"email from {names}"


def _looks(
    watch: Watch, starts: Sequence[Start], connected: Mapping[str, Sequence[str]]
) -> list[WatchPiece]:
    if watch.account is None:
        when = WatchPiece(" and ".join(map(_start_words, starts)), "looks_when")
        return [
            WatchPiece("Looks at "),
            *_names(watch.looks_at),
            WatchPiece(" "),
            when,
        ]
    if watch.is_wide:
        account = name_of_account(watch.account, connected)
        # An app's one account goes by the app's own id, as `gmail`.
        return [
            WatchPiece("Reads "),
            WatchPiece(f"all new email in {_capital(account)}", "looks_at"),
        ]
    return [WatchPiece("Reads email from "), *_names(watch.looks_at)]


def _names(watched: Sequence[Watched]) -> list[WatchPiece]:
    pieces: list[WatchPiece] = []
    for n, one in enumerate(watched):
        if n:
            pieces.append(WatchPiece(" and " if n == len(watched) - 1 else ", "))
        pieces.append(WatchPiece(one.name, "looks_at", one.at))
    return pieces


def _pages(watch: Watch) -> list[WatchRow]:
    # The service itself asks for each address again and again, so you see the whole
    # of it before you press Start, and not only what a model called it.
    if watch.account is not None:
        return []
    return [
        WatchRow(WatchPiece(_capital(one.name), "looks_at"), WatchPiece(one.at))
        for one in watch.looks_at
    ]


def _until(until: Until | None, today: date) -> list[WatchPiece]:
    if until is None:
        return []
    ends = [] if until.date is None else [_day(date.fromisoformat(until.date), today)]
    ends += [] if until.words is None else [until.words]
    return [WatchPiece(" until "), WatchPiece(" or ".join(ends), "until")]


def _tells(watch: Watch) -> list[WatchPiece]:
    if not watch.tells:
        return [
            WatchPiece("Tells you "),
            WatchPiece("what can't wait", "tells"),
            WatchPiece(", at most twice a day"),
        ]
    first = watch.tells[0]
    return [
        WatchPiece("Tells you about "),
        WatchPiece(first.about, "tells"),
        WatchPiece(", "),
        _when(first),
    ]


def _when(topic: Topic) -> WatchPiece:
    if topic.tell_at is None:
        return WatchPiece("right away", "when")
    at = short_time(time.fromisoformat(topic.tell_at))
    return WatchPiece(f"at {at}", "when")


def _start_words(start: Start) -> str:
    match start:
        case AtTimes(times, days):
            on = "every day" if days == WEEKDAYS else f"every {_joined(days)}"
            at = " and ".join(short_time(time.fromisoformat(each)) for each in times)
            return f"{on} at {at}"
        case Every(minutes):
            hours, left = divmod(minutes, 60)
            if left:
                return f"every {minutes} minutes"
            return "every hour" if hours == 1 else f"every {hours} hours"
        case _:
            raise ValueError("a check of pages starts at times or every so often")


def _joined(days: Sequence[str]) -> str:
    named = [_DAYS[day] for day in days]
    return named[0] if len(named) == 1 else f"{', '.join(named[:-1])} and {named[-1]}"


def _day(day: date, today: date) -> str:
    words = f"{_MONTHS[day.month - 1]} {day.day}"
    # The last day of a check is most often in the next few months.
    far = (day.year, day.month) > (today.year + 1, today.month)
    return f"{words}, {day.year}" if far or day < today else words


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]
