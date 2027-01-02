"""Reads the rows a look-up found out of the answer its tool gave. Pure.

A tool answers with JSON, and says where the list is and what is in each thing of
it by names. So code makes the rows, the same ones each time, and no model writes
them again.
"""

import json
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, tzinfo
from email.utils import parsedate_to_datetime
from itertools import islice
from typing import Final, cast

from lamplighter.core.sheet import SheetColumn
from lamplighter.ports import MOST_CELL_CHARS, JsonObject, JsonValue, SavedLookUp

NOT_JSON = (
    "{tool} answered in plain words, and only an answer in JSON can be read by code."
    " Write its rows with change_artifact instead."
)
NO_LIST = "There is no list at {at} in what {tool} gave. {instead}"
_LISTS_ARE = "The lists in it are at: {lists}. Give one of them as rows_at."
_NO_LISTS = "It holds no list. Write its rows with change_artifact instead."
NOT_IN_IT = (
    "Nothing that {tool} found has {names}. What they have is: {there}. Leave out a"
    " column that none of them says anything about."
)
_HOLDS_MORE = (
    'What is at {at} for "{column}" is not one value but holds {names}. Name one of'
    " them with a dot, such as {at}.{first}."
)
_THE_TOP: Final = "the top"
# What is looked at, and named to a model that gave a name that isn't there.
_MOST_LOOKED_AT = 20
_MOST_NAMED = 40
_DEEPEST_NAMED = 3
# A moment as a count since 1970, in seconds or in thousandths, as mail has it.
_SECONDS, _THOUSANDTHS = 10, 13


@dataclass(frozen=True, slots=True)
class FoundRows:
    """The rows found, each by its columns' names, and how many had no key.

    Those are left out: each look-up would add them once more.
    """

    rows: tuple[JsonObject, ...]
    without_key: int = 0


@dataclass(frozen=True, slots=True)
class NotRows:
    """Why no rows can be made of an answer, for the model that named the places."""

    why: str


class _Nothing:
    """Stands for a place that isn't there, which is not the same as an empty one."""


_NOTHING: Final = _Nothing()


def rows_found(
    answer: str, look_up: SavedLookUp, columns: Mapping[str, SheetColumn], zone: tzinfo
) -> FoundRows | NotRows:
    """Give the rows of an answer. `columns` are the table's, by their ids.

    A day is the one in `zone`. A column that is no longer in the table is left
    out, and a cell that a thing says nothing about is empty.
    """
    things = _things(answer, look_up)
    if isinstance(things, NotRows):
        return things
    filled = [
        (columns[each.column], each.found_at)
        for each in look_up.columns
        if each.column in columns
    ]
    rows: list[JsonObject] = []
    for thing in things:
        row: dict[str, JsonValue] = {}
        for column, found_at in filled:
            cell = _cell(_at(thing, found_at.split(".")), column, found_at, zone)
            if isinstance(cell, NotRows):
                return cell
            row[column.name] = cell
        rows.append(row)
    keys = [column.name for column, _ in filled if column.key]
    kept = [row for row in rows if any(row[key] not in (None, "") for key in keys)]
    return FoundRows(tuple(kept), len(rows) - len(kept))


def names_not_there(answer: str, look_up: SavedLookUp) -> str | None:
    """Say which of the places named are in nothing that was found, or None.

    It is for the model that names them the first time. Later on, a thing that
    none of today's have is only empty.
    """
    things = _things(answer, look_up)
    if isinstance(things, NotRows):
        return things.why
    missing = [
        each.found_at
        for each in look_up.columns
        if all(_is_nothing(_at(thing, each.found_at.split("."))) for thing in things)
    ]
    if not things or not missing:
        return None
    there = dict.fromkeys(
        name for thing in things[:_MOST_LOOKED_AT] for name in _names(thing)
    )
    return NOT_IN_IT.format(
        tool=look_up.tool,
        names=", ".join(missing),
        there=", ".join(islice(there, _MOST_NAMED)) or "no names",
    )


def _things(answer: str, look_up: SavedLookUp) -> Sequence[JsonValue] | NotRows:
    """Give the list the look-up names."""
    try:
        whole = cast(JsonValue, json.loads(answer))
    except (ValueError, RecursionError):
        return NotRows(NOT_JSON.format(tool=look_up.tool))
    if not isinstance(whole, list | dict):
        return NotRows(NOT_JSON.format(tool=look_up.tool))
    found = _list_at(whole, look_up.rows_at)
    if found is not None:
        return found
    lists = ", ".join(islice(_lists(whole), _MOST_NAMED))
    return NotRows(
        NO_LIST.format(
            at=look_up.rows_at or _THE_TOP,
            tool=look_up.tool,
            instead=_LISTS_ARE.format(lists=lists) if lists else _NO_LISTS,
        )
    )


def _list_at(whole: JsonValue, rows_at: str) -> Sequence[JsonValue] | None:
    """Give the list at a place, or None when what is there is no list.

    A name is never asked of a list on the way: an answer that became another
    kind of list would then look like one with nothing in it.
    """
    for step in rows_at.split(".") if rows_at else ():
        if isinstance(whole, list) and step.isdecimal():
            whole = whole[int(step)] if int(step) < len(whole) else None
        else:
            whole = whole.get(step) if isinstance(whole, dict) else None
    return whole if isinstance(whole, list) else None


def _at(value: JsonValue, path: Sequence[str]) -> JsonValue | _Nothing:
    """Give what is at a place. A name asked of a list is asked of each thing in it."""
    for place, step in enumerate(path):
        if isinstance(value, dict):
            if step not in value:
                return _NOTHING
            value = value[step]
        elif isinstance(value, list) and step.isdecimal():
            if int(step) >= len(value):
                return _NOTHING
            value = value[int(step)]
        elif isinstance(value, list):
            of_each = [_at(each, path[place:]) for each in value]
            return [each for each in of_each if not isinstance(each, _Nothing)]
        else:
            return _NOTHING
    return value


def _is_nothing(value: JsonValue | _Nothing) -> bool:
    return isinstance(value, _Nothing) or value == []


def _lists(value: JsonValue, before: str = "", deep: int = 0) -> Iterator[str]:
    if not isinstance(value, dict) or deep == _DEEPEST_NAMED:
        return
    for name, held in value.items():
        if isinstance(held, list):
            yield before + name
        yield from _lists(held, f"{before}{name}.", deep + 1)


def _names(value: JsonValue, before: str = "", deep: int = 0) -> Iterator[str]:
    """Give the names of the single values in a thing, those in its lists too."""
    if isinstance(value, list):
        value = value[0] if value else None
    if not isinstance(value, dict) or deep == _DEEPEST_NAMED:
        if before:
            yield before.removesuffix(".")
        return
    for name, held in value.items():
        yield from _names(held, f"{before}{name}.", deep + 1)


# --- one cell


def _cell(
    value: JsonValue | _Nothing, column: SheetColumn, found_at: str, zone: tzinfo
) -> JsonValue | NotRows:
    """Give a value as a cell of the column. What it can't hold its form refuses."""
    if isinstance(value, _Nothing):
        return None
    many = value if isinstance(value, list) else [value]
    for each in many:
        if isinstance(each, dict | list):
            return _holds_more(each, column, found_at)
    said = [each for each in many if each is not None]
    if not said:
        return None
    if column.form.type == "date":
        return _day(said[0], zone)
    if len(said) > 1:
        return _plain(", ".join(map(str, said)))
    return _plain(said[0]) if isinstance(said[0], str) else said[0]


def _holds_more(value: JsonValue, column: SheetColumn, found_at: str) -> NotRows:
    names = list(dict.fromkeys(islice(_names(value), _MOST_NAMED))) or ["0"]
    return NotRows(
        _HOLDS_MORE.format(
            at=found_at, column=column.name, names=", ".join(names), first=names[0]
        )
    )


def _plain(text: str) -> str:
    # A cell that starts with = would be a formula. Somebody else wrote this
    # text, so it only ever stands there as words.
    text = f" {text}" if text.startswith("=") else text
    return text[:MOST_CELL_CHARS]


def _day(value: JsonValue, zone: tzinfo) -> JsonValue:
    """Give the day of a moment where the user is. Another text stays as it is."""
    text = str(value).strip()
    try:
        if text.isdecimal() and len(text) in (_SECONDS, _THOUSANDTHS):
            seconds = int(text) / (1 if len(text) == _SECONDS else 1000)
            return _day_of(datetime.fromtimestamp(seconds, UTC), zone)
        return _day_of(datetime.fromisoformat(text), zone)
    except (ValueError, OverflowError):
        pass
    try:
        return _day_of(parsedate_to_datetime(text), zone)
    except (ValueError, OverflowError):
        return value


def _day_of(moment: datetime, zone: tzinfo) -> str:
    # A moment with no zone, or a day alone, says its own day.
    day: date = moment if moment.tzinfo is None else moment.astimezone(zone)
    return day.strftime("%Y-%m-%d")
