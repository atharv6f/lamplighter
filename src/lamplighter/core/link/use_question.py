"""What a question about your own use asks for: what to count, by what, and when."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal, cast

from lamplighter.ports import JsonObject, UseBy, UseCount

type UseWhen = Literal[
    "today",
    "yesterday",
    "this_week",
    "last_week",
    "this_month",
    "last_month",
    "last_7_days",
    "last_30_days",
    "all",
]

# The splits each count has, in the order they are told.
FITS: Mapping[UseCount, tuple[UseBy, ...]] = {
    "money": ("total", "model", "chat", "folder", "job", "day", "weekday", "run"),
    "work_time": (
        *("total", "tool", "model", "chat", "folder", "job"),
        *("day", "weekday", "hour", "part", "run", "step"),
    ),
    "messages": ("total", "model", "chat", "folder", "day", "weekday", "hour", "run"),
    "job_runs": ("total", "model", "job", "day", "weekday", "hour", "run"),
    "chats": ("total", "folder", "day", "weekday"),
    "tool_calls": (
        *("total", "tool", "chat", "folder", "job"),
        *("day", "weekday", "hour", "run"),
    ),
    "permission_asks": (
        *("total", "chat", "folder", "job"),
        *("day", "weekday", "hour", "run"),
    ),
    "tokens": ("total", "model", "chat", "folder", "job", "day", "weekday", "run"),
}
MOST_ROWS = 40
_ROWS = 10
_ROWS_BY_DAY = 31
_ONE_DAY = timedelta(days=1)
_WEEK = timedelta(days=7)


class NotAsked(ValueError):
    """A question that can't be counted. Its text tells the model what can be."""


@dataclass(frozen=True, slots=True)
class Only:
    """What to keep. Each is None for no such filter, and all that are set must fit."""

    kind: Literal["chats", "jobs"] | None = None
    about: str | None = None
    job: str | None = None
    tool: str | None = None
    model: str | None = None
    failed: bool = False

    def words(self) -> str:
        """Give the filters that are set, as the answer repeats them."""
        named = {
            "kind": self.kind,
            "about": self.about,
            "job": self.job,
            "tool": self.tool,
            "model": self.model,
        }
        said = [f"{key} {value}" for key, value in named.items() if value]
        return "; ".join([*said, "failed"] if self.failed else said)


@dataclass(frozen=True, slots=True)
class UseQuestion:
    """One question, with its days worked out. `first` is None for every day."""

    count: UseCount
    by: UseBy
    first: date | None
    last: date
    only: Only
    rows: int


def question_of(arguments: JsonObject, today: date) -> UseQuestion:
    """Read the tool's arguments, which fit its schema.

    Raises `NotAsked` for a split the count doesn't have or a day that is none.
    """
    count, by = cast(UseCount, arguments["count"]), cast(UseBy, arguments["by"])
    if by not in FITS[count]:
        raise NotAsked(
            f"{count} can't be split by {by}. It can be by: {', '.join(FITS[count])}."
        )
    first, last = _days(arguments, today)
    only = cast(JsonObject, arguments.get("only") or {})
    rows = arguments.get("rows")
    fewest = _ROWS_BY_DAY if by == "day" else _ROWS
    return UseQuestion(
        count=count,
        by=by,
        first=first,
        last=last,
        only=Only(
            kind=cast(Literal["chats", "jobs"] | None, only.get("kind")),
            about=_words(only, "about"),
            job=_words(only, "job"),
            tool=_words(only, "tool"),
            model=_words(only, "model"),
            failed=only.get("failed") is True,
        ),
        rows=rows if type(rows) is int else fewest,
    )


def _days(arguments: JsonObject, today: date) -> tuple[date | None, date]:
    first, last = arguments.get("from"), arguments.get("to")
    if first is None and last is None:
        return _known_days(cast(UseWhen, arguments.get("when", "all")), today)
    begins = None if first is None else _day(first)
    ends = today if last is None else _day(last)
    if begins is not None and begins > ends:
        raise NotAsked(f"from {begins} is after to {ends}.")
    return begins, ends


def _known_days(when: UseWhen, today: date) -> tuple[date | None, date]:
    monday = today - timedelta(days=today.weekday())
    month = today.replace(day=1)
    known: dict[UseWhen, tuple[date | None, date]] = {
        "today": (today, today),
        "yesterday": (today - _ONE_DAY, today - _ONE_DAY),
        "this_week": (monday, today),
        "last_week": (monday - _WEEK, monday - _ONE_DAY),
        "this_month": (month, today),
        "last_month": ((month - _ONE_DAY).replace(day=1), month - _ONE_DAY),
        "last_7_days": (today - timedelta(days=6), today),
        "last_30_days": (today - timedelta(days=29), today),
        "all": (None, today),
    }
    return known[when]


def _day(text: object) -> date:
    try:
        return date.fromisoformat(str(text))
    except ValueError:
        raise NotAsked(f"{text} is no day. Give one as 2026-12-31.") from None


def _words(only: JsonObject, key: str) -> str | None:
    # Words that are only spaces would fit everything, so they are no filter.
    value = only.get(key)
    return value.strip() or None if isinstance(value, str) else None
