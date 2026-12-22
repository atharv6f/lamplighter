"""Reads what Phoenix answers to a GraphQL question."""

import json
from typing import cast


def answered(body: bytes) -> dict[str, object] | None:
    """Give the answer's fields by name, or None for a body that holds none."""
    data = field(_read(body), "data")
    return cast(dict[str, object], data) if isinstance(data, dict) else None


def holds_errors(body: bytes) -> bool:
    """Say whether the answer reports an error.

    A field that could not be looked up is null beside it, exactly as a
    field with nothing to show is.
    """
    return bool(field(_read(body), "errors"))


def field(value: object, key: str) -> object:
    """Give the object's field, or None for a value that has none of that name."""
    if not isinstance(value, dict):
        return None
    return cast(dict[str, object], value).get(key)


def _read(body: bytes) -> object:
    try:
        return json.loads(body)
    # ValueError also covers a number too long to convert; RecursionError is
    # what deep nesting raises.
    except (ValueError, RecursionError):
        return None
