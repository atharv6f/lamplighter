"""Made-up values of any owner link record, built from the record's own types."""

import dataclasses
import types
from collections.abc import Mapping
from typing import (
    Any,
    Literal,
    TypeAliasType,
    Union,
    get_args,
    get_origin,
    get_type_hints,
)

from lamplighter.ports import owner_records
from lamplighter.ports.json_value import JsonValue

# A value of each kind of text whose form a handler checks, so a made-up
# request is one a client could send.
_TEXT_OF = {"Day": "2026-12-09", "Time": "2026-12-09T07:30:00.000Z"}
# Past this depth an optional field is left empty and a list is left empty,
# so a sample stays small.
_DEEP = 3


# A saved time and a day as the link writes them, so a call that checks
# its times and days takes the sample.
_CHECKED: dict[Any, str] = {
    owner_records.Time: "2026-11-26T07:35:12.345Z",
    owner_records.Day: "2026-11-26",
}


def sample(hint: Any, depth: int = 0) -> Any:
    """Give a made-up value of the type, with optional fields filled while shallow."""
    if hint is JsonValue:
        return {"made_up": [1, "two", None]}
    if hint in _CHECKED:
        return _CHECKED[hint]
    if isinstance(hint, TypeAliasType):
        return _alias(hint, depth)
    origin = get_origin(hint)
    if origin is Literal:
        return get_args(hint)[-1]
    if origin in (Union, types.UnionType):
        (member,) = [m for m in get_args(hint) if m is not type(None)]
        return None if depth > _DEEP else sample(member, depth)
    if origin is tuple:
        return () if depth > _DEEP else (sample(get_args(hint)[0], depth + 1),)
    if origin is Mapping:
        return {"made_up_key": sample(get_args(hint)[1], depth + 1)}
    if dataclasses.is_dataclass(hint):
        return _record(hint, depth, {})
    return {str: "made-up text", int: 7, bool: True, float: 2.5}[hint]


def _alias(hint: TypeAliasType, depth: int) -> Any:
    # A named union is given its first case, and a named text its sample.
    tagged = owner_records.UNIONS.get(hint.__name__)
    if tagged is not None:
        return _record(next(iter(tagged.cases.values())), depth, {})
    if hint.__name__ in _TEXT_OF:
        return _TEXT_OF[hint.__name__]
    return sample(hint.__value__, depth)


def sample_record(record: Any, **fixed: Any) -> Any:
    """Give a made-up record of the type, with the fields named set as given."""
    return _record(record, 0, fixed)


def _record(record: Any, depth: int, fixed: dict[str, Any]) -> Any:
    hints = get_type_hints(record)
    values = {
        f.name: fixed[f.name] if f.name in fixed else sample(hints[f.name], depth + 1)
        for f in dataclasses.fields(record)
    }
    return record(**values)
