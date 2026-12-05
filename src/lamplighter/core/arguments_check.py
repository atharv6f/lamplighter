"""Checks a tool call's arguments against the tool's schema, before anything runs.

Fourteen keywords of JSON Schema are checked, and eleven more that assert
nothing are passed over. That covers every built-in tool and nearly every
tool of the connectors' servers. A schema with any other keyword is
refused before it is used, so the check never passes a rule it did not
read. Nothing is converted: a text where a number belongs is a problem,
and the sentence says so.
"""

import json
from collections.abc import Mapping, Sequence
from typing import cast

from lamplighter.ports import JsonObject, JsonValue

_TYPES = ("object", "array", "string", "integer", "number", "boolean", "null")
_CHECKED = frozenset(
    {
        "type",
        "properties",
        "required",
        "additionalProperties",
        "enum",
        "minimum",
        "maximum",
        "minLength",
        "maxLength",
        "items",
        "minItems",
        "maxItems",
        "anyOf",
        "propertyNames",
    }
)
# Keywords that say something to a reader and assert nothing of a value,
# so the check passes them over. An MCP server's schemas use them, and
# `x-mcp-header` is MCP's own, naming a header the argument is sent in.
# `format` (such as "int32" or "byte") is a note too: JSON Schema
# 2020-12 makes it an annotation unless a schema asks for its assertion
# vocabulary, so a value in another format is the server's to refuse.
# Google's servers put `x-google-enum-descriptions` beside an enum: one
# line about each of its values.
_NOTES = frozenset(
    {
        "description",
        "title",
        "default",
        "examples",
        "deprecated",
        "readOnly",
        "$schema",
        "$comment",
        "format",
        "x-mcp-header",
        "x-google-enum-descriptions",
    }
)
_KNOWN = _CHECKED | _NOTES
# A value is checked against every form of an `anyOf` in turn, and against
# every form of any `anyOf` inside those, so nested forms multiply the work
# of each call's check. The bound keeps it small: real tools nest a few
# forms in a few.
_MOST_FORMS = 64
_TOP = "the arguments"
# The sentences go back to the model in its next request. A list of
# thousands of bad items would give thousands of them, and a long name the
# model made up would be copied whole, so both are bounded.
_MOST_PROBLEMS = 20
_MOST_NAME_CHARS = 64


def problems(schema: JsonObject, arguments: JsonObject) -> tuple[str, ...]:
    """Give one short sentence for each way the arguments break the schema.

    An empty answer means they fit. Past 20 sentences, the 21st says how
    many more there were. The schema must be one that `unsupported` finds
    nothing in.
    """
    found: list[str] = []
    _check(schema, arguments, _TOP, found)
    if len(found) <= _MOST_PROBLEMS:
        return tuple(found)
    more = len(found) - _MOST_PROBLEMS
    said = "1 more problem" if more == 1 else f"{more:,} more problems"
    return (*found[:_MOST_PROBLEMS], f"and {said}")


def unsupported(schema: JsonObject) -> tuple[str, ...]:
    """Name each part of a schema that the check does not know.

    The top level must be an object schema. An empty answer means the check
    understands the whole schema.
    """
    found: list[str] = []
    if schema.get("type") != "object":
        found.append("the top level is not an object schema")
    _known_parts(schema, "", found)
    return tuple(found)


def _known_parts(
    schema: JsonObject, where: str, found: list[str], forms_above: int = 1
) -> None:
    for keyword, value in schema.items():
        named = f"{where}{keyword}"
        if keyword not in _KNOWN:
            found.append(named)
        elif not _well_formed(keyword, value):
            found.append(f"{named} as written")
    properties = schema.get("properties")
    if isinstance(properties, dict):
        for name, inner in properties.items():
            if isinstance(inner, dict):
                _known_parts(inner, f"{where}{name}.", found, forms_above)
            else:
                found.append(f"{where}properties.{name} as written")
    for inner, place, forms in _inner_schemas(schema, where, forms_above):
        if forms > _MOST_FORMS:
            found.append(f"{where}anyOf nested past {_MOST_FORMS} forms in all")
            return
        _known_parts(inner, place, found, forms)


def _inner_schemas(
    schema: JsonObject, where: str, forms_above: int
) -> list[tuple[JsonObject, str, int]]:
    # The schemas the check reads below this one, other than its
    # properties: each with the place its keywords are named by, and how
    # many ways the forms above it multiply into.
    inner: list[tuple[JsonObject, str, int]] = []
    for keyword in ("items", "additionalProperties", "propertyNames"):
        value = schema.get(keyword)
        if isinstance(value, dict):
            inner.append((value, f"{where}{keyword}.", forms_above))
    forms = schema.get("anyOf")
    listed = forms if isinstance(forms, list) else []
    for place, form in enumerate(listed):
        if isinstance(form, dict):
            inner.append((form, f"{where}anyOf[{place}].", forms_above * len(listed)))
    return inner


def _well_formed(keyword: str, value: JsonValue) -> bool:  # noqa: C901
    # One branch per keyword keeps each shape next to its name.
    if keyword == "type":
        return _type_names(value) is not None
    if keyword in ("properties", "items", "propertyNames"):
        return isinstance(value, dict)
    if keyword == "required":
        return isinstance(value, list) and all(isinstance(n, str) for n in value)
    if keyword == "additionalProperties":
        return isinstance(value, bool | dict)
    if keyword == "anyOf":
        return (
            isinstance(value, list)
            and bool(value)
            and all(isinstance(form, dict) for form in value)
        )
    if keyword == "enum":
        return isinstance(value, list) and bool(value)
    if keyword in ("minimum", "maximum"):
        return _is_number(value)
    if keyword in ("minLength", "maxLength", "minItems", "maxItems"):
        return type(value) is int and value >= 0
    return _well_formed_note(keyword, value)


def _well_formed_note(keyword: str, value: JsonValue) -> bool:
    if keyword == "default":
        return True
    if keyword == "examples":
        return isinstance(value, list)
    if keyword == "x-google-enum-descriptions":
        return isinstance(value, list) and all(isinstance(n, str) for n in value)
    if keyword in ("deprecated", "readOnly"):
        return isinstance(value, bool)
    return isinstance(value, str)


def _type_names(value: JsonValue) -> tuple[str, ...] | None:
    # A type is one name, or a list of different names any one of which fits.
    names = [value] if isinstance(value, str) else value
    if not isinstance(names, list) or not names:
        return None
    if not all(isinstance(name, str) and name in _TYPES for name in names):
        return None
    if len(set(cast(list[str], names))) != len(names):
        return None
    return tuple(cast(list[str], names))


def _check(schema: JsonObject, value: JsonValue, where: str, found: list[str]) -> None:
    wanted = _type_names(schema.get("type", []))
    if wanted is not None and not any(_is_type(value, name) for name in wanted):
        named = " or ".join(_named(name) for name in wanted)
        found.append(f"{where}: must be {named}, not {_kind_of(value)}")
        return
    _check_forms(schema, value, where, found)
    _check_enum(schema, value, where, found)
    _check_bounds(schema, value, where, found)
    _check_lengths(schema, value, where, found)
    if isinstance(value, dict):
        _check_object(schema, value, where, found)
    elif isinstance(value, list):
        _check_items(schema, value, where, found)


def _check_forms(
    schema: JsonObject, value: JsonValue, where: str, found: list[str]
) -> None:
    forms = schema.get("anyOf")
    if not isinstance(forms, list):
        return
    for form in forms:
        missed: list[str] = []
        _check(cast(JsonObject, form), value, where, missed)
        if not missed:
            return
    # Each form's own sentences would say the value is wrong in several
    # ways at once, most of them about forms the model never meant, so one
    # sentence stands for all.
    found.append(f"{where}: fits none of the {len(forms)} forms it may take")


def _check_enum(
    schema: JsonObject, value: JsonValue, where: str, found: list[str]
) -> None:
    allowed = schema.get("enum")
    if not isinstance(allowed, list):
        return
    if not any(_same(value, option) for option in allowed):
        listed = ", ".join(json.dumps(option, ensure_ascii=False) for option in allowed)
        found.append(f"{where}: must be one of {listed}")


def _check_bounds(
    schema: JsonObject, value: JsonValue, where: str, found: list[str]
) -> None:
    if not _is_number(value):
        return
    number = cast(int | float, value)
    low, high = schema.get("minimum"), schema.get("maximum")
    if _is_number(low) and number < cast(int | float, low):
        found.append(f"{where}: must be at least {low}")
    if _is_number(high) and number > cast(int | float, high):
        found.append(f"{where}: must be at most {high}")


def _check_lengths(
    schema: JsonObject, value: JsonValue, where: str, found: list[str]
) -> None:
    if not isinstance(value, str):
        return
    shortest, longest = schema.get("minLength"), schema.get("maxLength")
    if type(shortest) is int and len(value) < shortest:
        found.append(f"{where}: must have at least {shortest} characters")
    if type(longest) is int and len(value) > longest:
        found.append(f"{where}: must have at most {longest} characters")


def _check_object(
    schema: JsonObject, value: Mapping[str, JsonValue], where: str, found: list[str]
) -> None:
    properties = schema.get("properties")
    listed = properties if isinstance(properties, dict) else {}
    required = schema.get("required")
    for name in required if isinstance(required, list) else []:
        if isinstance(name, str) and name not in value:
            found.append(f"{_inside(where, name)}: is required")
    others = schema.get("additionalProperties")
    names = schema.get("propertyNames")
    for name, given in value.items():
        shown = (
            name if len(name) <= _MOST_NAME_CHARS else f"{name[:_MOST_NAME_CHARS]}..."
        )
        if isinstance(names, dict):
            _check(
                cast(JsonObject, names), name, f"{_inside(where, shown)}'s name", found
            )
        inner = listed.get(name)
        if isinstance(inner, dict):
            _check(inner, given, _inside(where, name), found)
        elif isinstance(others, dict):
            _check(cast(JsonObject, others), given, _inside(where, shown), found)
        elif others is False:
            found.append(f"{_inside(where, shown)}: is not an argument of this tool")


def _check_items(
    schema: JsonObject, value: Sequence[JsonValue], where: str, found: list[str]
) -> None:
    fewest, most = schema.get("minItems"), schema.get("maxItems")
    if type(fewest) is int and len(value) < fewest:
        found.append(f"{where}: must have at least {fewest} items")
    if type(most) is int and len(value) > most:
        found.append(f"{where}: must have at most {most} items")
    items = schema.get("items")
    if isinstance(items, dict):
        for place, item in enumerate(value):
            _check(items, item, f"{where}[{place}]", found)


def _inside(where: str, name: str) -> str:
    return name if where == _TOP else f"{where}.{name}"


def _is_type(value: JsonValue, wanted: str) -> bool:
    # bool is a kind of int in Python, and JSON keeps the two apart.
    match wanted:
        case "object":
            return isinstance(value, dict)
        case "array":
            return isinstance(value, list)
        case "string":
            return isinstance(value, str)
        case "integer":
            return type(value) is int
        case "number":
            return _is_number(value)
        case "boolean":
            return isinstance(value, bool)
        case _:
            return value is None


def _is_number(value: object) -> bool:
    return type(value) in (int, float)


def _same(value: JsonValue, option: JsonValue) -> bool:
    # True == 1 in Python, so the types must match as well as the values.
    return _kind_of(value) == _kind_of(option) and value == option


_ARTICLES = {
    "object": "an object",
    "array": "an array",
    "string": "a string",
    "integer": "an integer",
    "number": "a number",
    "boolean": "a boolean",
    "null": "null",
}


def _named(wanted: str) -> str:
    return _ARTICLES[wanted]


def _kind_of(value: JsonValue) -> str:
    if isinstance(value, bool):
        return _ARTICLES["boolean"]
    if type(value) is int:
        return _ARTICLES["integer"]
    if isinstance(value, float):
        return _ARTICLES["number"]
    if isinstance(value, str):
        return _ARTICLES["string"]
    if isinstance(value, dict):
        return _ARTICLES["object"]
    if isinstance(value, Sequence):
        return _ARTICLES["array"]
    return _ARTICLES["null"]
