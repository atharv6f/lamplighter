"""Writes each shared definition of a tool's schema into the places that use it.

A server can name a part of its schema once, under `$defs`, and point to
it with `$ref` wherever it is used. The argument check reads only plain
schemas, so each pointer where the check reads a schema, in `properties`
or `items`, is replaced by a copy before the check sees the schema. A
pointer anywhere else is left in place, where the check names it.
"""

import json
from collections.abc import Mapping
from typing import Any, cast

from lamplighter.ports import JsonObject

_PREFIX = "#/$defs/"
# Only notes, which assert nothing, may sit beside a pointer. Any other
# keyword there would change what the copy allows: `additionalProperties`
# reads only the `properties` beside it, so joining the two into one
# schema would let through what the server's own schema refuses. Where
# the pointer and the definition both have a note, the pointer's is kept:
# it speaks of this use.
_NOTES_BESIDE_A_POINTER = frozenset({"description", "title", "deprecated"})
# One definition can be copied many times over, and the written-out schema
# goes to the model in every request. So the copies' text is bounded: a
# quarter of a megabyte is far past any real tool, whose copies are a few
# thousand bytes, and keeps a small schema from writing out to gigabytes.
_MOST_COPIED_BYTES = 262_144
# Each level is a call here, so the bound keeps the walk inside Python's
# stack. The caller checks the result's nesting against its own bound.
_MOST_LEVELS = 64


class _CannotInline(Exception):
    """A part of the schema that cannot be written out."""


def inlined(schema: JsonObject) -> JsonObject | str:
    """Give the schema with each `$ref` to its own `$defs` replaced by a copy.

    Or give one line naming the part that stops it: a `$defs` that is not
    an object of objects, a pointer that is not `#/$defs/` and a plain name
    defined there, a definition that refers to itself, a keyword other than
    a note beside a pointer, copies over 262,144 bytes of text, or copies
    nested more than 64 levels. A schema with no top-level `$defs` comes
    back as it is, and the result has no top-level `$defs`.
    """
    if "$defs" not in schema:
        return schema
    definitions = schema["$defs"]
    if not isinstance(definitions, dict) or not all(
        isinstance(each, dict) for each in definitions.values()
    ):
        return "$defs as written"
    walk = _Walk(cast(Mapping[str, JsonObject], definitions))
    body = {key: value for key, value in schema.items() if key != "$defs"}
    try:
        return walk.schema(body, "", 0)
    except _CannotInline as stopped:
        return str(stopped)


class _Walk:
    """One writing-out of a schema, with the bytes of text it has copied."""

    def __init__(self, definitions: Mapping[str, JsonObject]) -> None:
        self._definitions = definitions
        self._copied_bytes = 0
        # The names being written out right now, outermost first: a name
        # met again inside itself would never end.
        self._open: list[str] = []

    def schema(self, schema: JsonObject, where: str, level: int) -> JsonObject:
        if level > _MOST_LEVELS:
            raise _CannotInline(f"{where}$ref nests more than {_MOST_LEVELS} deep")
        written = self._parts(schema, where, level)
        if "$ref" not in written:
            return written
        pointer = written.pop("$ref")
        return self._joined(self._pointed_at(pointer, where, level), written, where)

    def _parts(self, schema: JsonObject, where: str, level: int) -> dict[str, Any]:
        written = dict(schema)
        properties = schema.get("properties")
        if isinstance(properties, dict):
            written["properties"] = {
                name: self.schema(inner, f"{where}{name}.", level + 1)
                if isinstance(inner, dict)
                else inner
                for name, inner in properties.items()
            }
        items = schema.get("items")
        if isinstance(items, dict):
            written["items"] = self.schema(items, f"{where}items.", level + 1)
        return written

    def _pointed_at(self, pointer: object, where: str, level: int) -> JsonObject:
        name = pointer[len(_PREFIX) :] if isinstance(pointer, str) else ""
        # A `/`, `~` or `%` in a pointer's name is a step or an escape, so
        # the name would not be the key it reads as. No such pointer is read.
        if (
            not isinstance(pointer, str)
            or not pointer.startswith(_PREFIX)
            or any(mark in name for mark in "/~%")
            or name not in self._definitions
        ):
            raise _CannotInline(f"{where}$ref as written")
        if name in self._open:
            raise _CannotInline(f"$defs.{name} refers to itself")
        self._count(self._definitions[name])
        self._open.append(name)
        copied = self.schema(self._definitions[name], where, level + 1)
        self._open.pop()
        return copied

    def _count(self, definition: JsonObject) -> None:
        # A copy's own pointers are counted when they are copied in turn.
        text = json.dumps(definition, ensure_ascii=False, separators=(",", ":"))
        self._copied_bytes += len(text.encode())
        if self._copied_bytes > _MOST_COPIED_BYTES:
            raise _CannotInline(
                f"copies of $defs over {_MOST_COPIED_BYTES:,} bytes of text"
            )

    def _joined(
        self, copied: JsonObject, beside: Mapping[str, Any], where: str
    ) -> JsonObject:
        joined = dict(copied)
        for keyword, value in beside.items():
            if keyword not in _NOTES_BESIDE_A_POINTER:
                raise _CannotInline(f"{where}{keyword} beside $ref as written")
            joined[keyword] = value
        return joined
