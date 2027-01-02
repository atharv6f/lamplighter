"""Turns port records into plain JSON values and back."""

import dataclasses
import functools
import types
from collections.abc import Callable, Mapping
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

from lamplighter.ports.json_value import JsonValue


def to_plain(value: object) -> JsonValue:
    """Give the JSON form of a record or of any value inside one."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            f.name: to_plain(getattr(value, f.name)) for f in dataclasses.fields(value)
        }
    if isinstance(value, Mapping):
        items = cast(Mapping[str, object], value)
        return {key: to_plain(item) for key, item in items.items()}
    if isinstance(value, (tuple, list)):
        return [to_plain(item) for item in cast(list[object], value)]
    return cast(JsonValue, value)


def from_plain[T](record_type: type[T], data: JsonValue) -> T:
    """Rebuild a record from its JSON form, which must hold exactly its fields.

    Raises ValueError when the data does not fit the record, because data that
    was written by `to_plain` always fits.
    """
    return cast(T, _read(record_type, data, _exact_record))


def from_stored[T](record_type: type[T], data: JsonValue) -> T:
    """Rebuild a record from data that was saved, maybe by older or newer code.

    A field the record does not have is ignored, because newer code may have
    added it. A field saved under its first name is read as that field. One
    the record has and the data lacks takes the record's default, because
    older code did not know it. Raises ValueError when a field with no
    default is missing or a value has the wrong type.
    """
    return cast(T, _read(record_type, data, _stored_record))


# What older code called a field, by its name now.
_FIRST_NAMES = {"kept_here": "private"}

type _RecordReader = Callable[[Any, Any], Any]


@functools.cache
def _field_types(record_type: Any) -> dict[str, Any]:
    # Working out a record's field types from its annotations takes tens of
    # microseconds, and a session's events are read field by field, so a
    # long session's thousands of events asked it hundreds of thousands of
    # times. A record type's fields never change while the code runs. The
    # dict is shared, so nothing may change it.
    return get_type_hints(record_type)


def _read(hint: Any, data: Any, record: _RecordReader) -> Any:
    if isinstance(hint, TypeAliasType):
        return _read(hint.__value__, data, record)
    origin = get_origin(hint)
    if origin is Literal:
        return _read_literal(hint, data)
    if origin in (Union, types.UnionType):
        return _read_union(hint, data, record)
    if origin is tuple:
        item_hint = get_args(hint)[0]
        return tuple(_read(item_hint, item, record) for item in _expect(list, data))
    if origin is Mapping:
        return _expect(dict, data)
    if dataclasses.is_dataclass(hint):
        return record(hint, data)
    return _expect(hint, data)


def _expect(plain_type: Any, data: Any) -> Any:
    # An exact type check, because bool is a subclass of int and must not pass as one.
    if type(data) is not plain_type:
        raise ValueError(f"expected {plain_type.__name__}, got {type(data).__name__}")
    return data


def _read_literal(hint: Any, data: Any) -> Any:
    if data not in get_args(hint):
        raise ValueError(f"{data!r} is not one of {get_args(hint)}")
    return data


def _read_union(hint: Any, data: Any, record: _RecordReader) -> Any:
    members = [m for m in get_args(hint) if m is not type(None)]
    if data is None and len(members) < len(get_args(hint)):
        return None
    if len(members) == 1:
        return _read(members[0], data, record)
    words = _words(members)
    if words is not None:
        if data not in words:
            raise ValueError(f"{data!r} is not one of {words}")
        return data
    tag = _tag(tuple(members))
    word = _expect(dict, data).get(tag)
    for member in members:
        if get_args(_field_types(member)[tag]) == (word,):
            return record(member, data)
    raise ValueError(f"no record has {tag} {word!r}")


@functools.cache
def _tag(members: tuple[Any, ...]) -> str:
    # A union of records is told apart by the first field that each member
    # fixes to a word of its own: `kind` for a row, `stage` for a move.
    # Like the field types, it is worked out once for each union.
    hints = [_field_types(member) for member in members]
    for name in hints[0]:
        words = [_one_word(found.get(name)) for found in hints]
        if None not in words and len(set(words)) == len(words):
            return name
    raise TypeError(f"no field tells the records {members} apart")


def _one_word(hint: Any) -> object | None:
    if get_origin(hint) is Literal and len(get_args(hint)) == 1:
        return get_args(hint)[0]
    return None


def _words(members: list[Any]) -> tuple[Any, ...] | None:
    # A union whose every member is a set of words, maybe through an alias
    # or another union, is one set of words. Any other member makes it a
    # union of records.
    words: list[Any] = []
    for member in members:
        while isinstance(member, TypeAliasType):
            member = member.__value__
        origin = get_origin(member)
        if origin is Literal:
            words.extend(get_args(member))
        elif origin in (Union, types.UnionType):
            inner = _words(list(get_args(member)))
            if inner is None:
                return None
            words.extend(inner)
        else:
            return None
    return tuple(words)


def _exact_record(record_type: Any, data: Any) -> Any:
    plain = _expect(dict, data)
    names = {f.name for f in dataclasses.fields(record_type)}
    if plain.keys() != names:
        raise ValueError(
            f"{record_type.__name__} needs exactly the fields {sorted(names)}"
        )
    hints = _field_types(record_type)
    return record_type(
        **{name: _read(hints[name], plain[name], _exact_record) for name in names}
    )


def _stored_record(record_type: Any, data: Any) -> Any:
    plain = _expect(dict, data)
    hints = _field_types(record_type)
    values: dict[str, Any] = {}
    for f in dataclasses.fields(record_type):
        first = _FIRST_NAMES.get(f.name)
        saved_as = f.name if f.name in plain or first is None else first
        if saved_as in plain:
            values[f.name] = _read(hints[f.name], plain[saved_as], _stored_record)
        elif not _has_default(f):
            raise ValueError(f"{record_type.__name__} is missing the field {f.name}")
    return record_type(**values)


def _has_default(f: dataclasses.Field[Any]) -> bool:
    return (
        f.default is not dataclasses.MISSING
        or f.default_factory is not dataclasses.MISSING
    )
