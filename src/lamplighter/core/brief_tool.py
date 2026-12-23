"""An account's tool in its short form: what it is, and what a call of it takes. Pure.

The short form is small enough for every connected account's reads to be listed
from a chat's first request. It holds none of the server's own prose: the text
is made of the tool's name and of what your connector file says its set is
for, and of the server's schema only the names, the types and the choices that
read as names are kept. So it needs no more trust in a server than a call of
the tool does.
"""

import re

from lamplighter.ports import JsonObject, JsonValue, ToolSpec

# What a call must fit, less the keywords that hold text or only bound a value.
# A call is still checked against the whole schema.
_KEPT = ("type", "required", "additionalProperties")
_ONE_INSIDE = ("items", "additionalProperties")
_LIST_INSIDE = ("anyOf", "oneOf", "allOf")
_NAME = re.compile(r"[\w.$-]{1,64}", re.ASCII)


def brief_spec(spec: ToolSpec, title: str, about: str) -> ToolSpec:
    """Give the short form of a tool of the account `title`.

    `about` is what your connector file says the tool's set is for.
    """
    does = spec.name.split("__", 1)[1].replace("_", " ").capitalize()
    return ToolSpec(
        spec.name,
        f"{does}, in the user's {title} account. {about}",
        brief_schema(spec.arguments_schema),
    )


def brief_schema(schema: JsonObject) -> JsonObject:
    """Give a schema's names, types and choices, with no text of the server's."""
    kept: JsonObject = {key: schema[key] for key in _KEPT if key in schema}
    properties = schema.get("properties")
    if isinstance(properties, dict):
        kept["properties"] = {name: _brief(inner) for name, inner in properties.items()}
    for key in _ONE_INSIDE:
        if isinstance(schema.get(key), dict):
            kept[key] = _brief(schema[key])
    for key in _LIST_INSIDE:
        inside = schema.get(key)
        if isinstance(inside, list):
            kept[key] = [_brief(each) for each in inside]
    choices = schema.get("enum")
    if isinstance(choices, list) and all(map(_is_plain, choices)):
        kept["enum"] = choices
    return kept


def _brief(value: JsonValue) -> JsonValue:
    return brief_schema(value) if isinstance(value, dict) else value


def _is_plain(value: JsonValue) -> bool:
    return not isinstance(value, str) or _NAME.fullmatch(value) is not None
