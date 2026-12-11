"""Turns the owner link's records into JSON and back, by the contract's growth rules.

The service reads what a client sends strictly, and a client reads what the
service gives leniently. The two differ on purpose:

| The JSON holds               | `read_request` (strict) | `read_result` (lenient) |
|------------------------------|-------------------------|-------------------------|
| A field the record lacks     | Unfit, naming the field | Ignored                 |
| A value a list does not have | Unfit, naming the field | Kept as its text        |
| A case a union does not have | Unfit, naming the field | Skipped (see below)     |

The contract says a reader skips a case it does not know. Inside a list the
item is left out. Anywhere else the nearest list item that holds it is left
out, so a change whose item is of an unknown kind is dropped whole. With no
list around it, the whole result is `UnknownCase`, which the caller skips.
`Unfit` is kept for JSON that is broken, never for JSON that is newer.

A typo in an act's field must never be dropped quietly, and a made-up value
must never reach a handler. A newer service may add fields, values and cases,
and an older client must keep working.
"""

import dataclasses
import functools
import keyword
import types
from collections.abc import Mapping
from dataclasses import dataclass
from typing import (
    Any,
    Literal,
    TypeAliasType,
    Union,
    cast,
    get_args,
    get_origin,
    get_type_hints,
)

from lamplighter.ports import owner_records
from lamplighter.ports.json_value import JsonValue


@dataclass(frozen=True, slots=True)
class Unfit:
    """Why some JSON does not fit a record: where in it, and what is wrong."""

    where: str
    problem: str


@dataclass(frozen=True, slots=True)
class UnknownCase:
    """A result that is a case a newer service added. The reader skips it."""

    where: str
    tag: str


def to_wire(record: object) -> dict[str, JsonValue]:
    """Give a record as the JSON object the wire carries."""
    return cast(dict[str, JsonValue], _plain(record))


def read_request[T](record_type: type[T], data: JsonValue) -> T | Unfit:
    """Read what a client sent. Anything the record does not name is Unfit."""
    return _read_top(record_type, data, strict=True)


def read_result[T](record_type: type[T], data: JsonValue) -> T | Unfit | UnknownCase:
    """Read what the service gave. What a newer service added is passed over."""
    try:
        return _read_top(record_type, data, strict=False)
    except _UnknownCase as found:
        return UnknownCase(found.where, found.tag)


# The reader walks nested records, so a misfit deep inside is raised and
# turned into a value at the top. Neither exception leaves this file.
class _Unfit(Exception):
    """Raised inside a read, and turned into an `Unfit` value at its top."""

    def __init__(self, where: str, problem: str) -> None:
        super().__init__(where, problem)
        self.unfit = Unfit(where, problem)


class _UnknownCase(Exception):
    """Raised by a lenient read at a union case it does not know.

    The nearest list catches it and leaves the item out.
    """

    def __init__(self, where: str, tag: str) -> None:
        super().__init__(where, tag)
        self.where = where
        self.tag = tag


def _read_top[T](record_type: type[T], data: JsonValue, strict: bool) -> T | Unfit:
    try:
        return cast(T, _Reader(strict).read(record_type, data, ""))
    except _Unfit as found:
        return found.unfit


def _plain(value: object) -> JsonValue:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            _wire_name(f.name): _plain(getattr(value, f.name))
            for f in dataclasses.fields(value)
        }
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in cast(Mapping[str, object], value).items()}
    if isinstance(value, tuple):
        return [_plain(item) for item in cast(tuple[object, ...], value)]
    return cast(JsonValue, value)


def _wire_name(name: str) -> str:
    # The generated records add `_` to a field named with a Python word.
    stem = name.removesuffix("_")
    return stem if stem != name and keyword.iskeyword(stem) else name


@functools.cache
def _fields(record_type: type) -> tuple[tuple[str, str, Any, bool], ...]:
    """Give each field's wire name, Python name, type, and whether it is optional."""
    hints = get_type_hints(record_type)
    return tuple(
        (
            _wire_name(f.name),
            f.name,
            hints[f.name],
            f.default is not dataclasses.MISSING,
        )
        for f in dataclasses.fields(record_type)
    )


def _at(where: str, name: str) -> str:
    return f"{where}.{name}" if where else name


@dataclass(frozen=True, slots=True)
class _Reader:
    strict: bool

    def read(self, hint: Any, data: Any, where: str) -> Any:
        if hint is JsonValue:
            return data
        if isinstance(hint, TypeAliasType):
            tagged = owner_records.UNIONS.get(hint.__name__)
            if tagged is not None:
                return self._case(tagged, data, where)
            return self.read(hint.__value__, data, where)
        origin = get_origin(hint)
        if origin is Literal:
            return self._enum_value(hint, data, where)
        if origin in (Union, types.UnionType):
            return self._optional(hint, data, where)
        if origin is tuple:
            return self._list(get_args(hint)[0], data, where)
        if origin is Mapping:
            return self._table(get_args(hint)[1], data, where)
        if isinstance(hint, type) and dataclasses.is_dataclass(hint):
            return self._record(hint, data, where)
        return _exactly(hint, data, where)

    def _enum_value(self, hint: Any, data: Any, where: str) -> Any:
        if data in get_args(hint):
            return data
        if not self.strict and type(data) is str:
            return data
        raise _Unfit(where, f"{data!r} is not one of {get_args(hint)}")

    def _optional(self, hint: Any, data: Any, where: str) -> Any:
        # The generated records use a union only as `T | None`.
        if data is None:
            return None
        (member,) = [m for m in get_args(hint) if m is not type(None)]
        return self.read(member, data, where)

    def _list(self, item_hint: Any, data: Any, where: str) -> tuple[Any, ...]:
        items: list[Any] = []
        for index, item in enumerate(_exactly(list, data, where)):
            try:
                items.append(self.read(item_hint, item, f"{where}[{index}]"))
            except _UnknownCase:
                continue
        return tuple(items)

    def _table(self, value_hint: Any, data: Any, where: str) -> dict[str, Any]:
        found = _exactly(dict, data, where)
        return {
            key: self.read(value_hint, value, _at(where, key))
            for key, value in found.items()
        }

    def _case(self, tagged: owner_records.Tagged, data: Any, where: str) -> Any:
        tag = _exactly(dict, data, where).get(tagged.tag)
        record_type = tagged.cases.get(tag) if type(tag) is str else None
        if record_type is not None:
            return self._record(record_type, data, where)
        if self.strict:
            raise _Unfit(
                _at(where, tagged.tag), f"{tag!r} is not one of {tuple(tagged.cases)}"
            )
        if type(tag) is not str:
            raise _Unfit(
                _at(where, tagged.tag), f"expected str, got {type(tag).__name__}"
            )
        raise _UnknownCase(_at(where, tagged.tag), tag)

    def _record(self, record_type: type, data: Any, where: str) -> Any:
        found = _exactly(dict, data, where)
        fields = _fields(record_type)
        if self.strict:
            known = {wire for wire, _, _, _ in fields}
            for key in found:
                if key not in known:
                    raise _Unfit(_at(where, key), "is not a field here")
        values: dict[str, Any] = {}
        for wire, name, hint, optional in fields:
            if wire in found:
                values[name] = self.read(hint, found[wire], _at(where, wire))
            elif not optional:
                raise _Unfit(_at(where, wire), "is needed and missing")
        return record_type(**values)


def _exactly(plain_type: Any, data: Any, where: str) -> Any:
    # JSON has one kind of number. A whole number may stand where a fraction can.
    if plain_type is float and type(data) is int:
        return float(data)
    # An exact check, because bool is a kind of int in Python and not in JSON.
    if type(data) is not plain_type:
        raise _Unfit(
            where, f"expected {plain_type.__name__}, got {type(data).__name__}"
        )
    return data
