"""An account's tool in its short form: what it is, and what a call of it takes. Pure.

The short form is small enough for every connected account's reads to be listed
from a chat's first request, so a model sees what it can look in without
asking first. It holds none of the server's own prose: the text is made of the
tool's name and of what your connector file says its set is for, and of the
server's schema only names, types and choices are kept, each short and with no
space. So it puts no text in a chat that could ask the model for something.
"""

import re

from lamplighter.ports import JsonObject, JsonValue, ToolSpec

# The keywords that are kept as they are. The rest say something to a reader,
# or bound a value, and a call is checked against the whole schema anyway.
_KEPT = ("type", "required", "additionalProperties", "enum")
_PLAIN = re.compile(r"[\w.$/-]{1,64}", re.ASCII)


def brief_spec(spec: ToolSpec, title: str, about: str) -> ToolSpec | None:
    """Give the short form of a tool of the account `title`, or None if it has none.

    `about` is what your connector file says the tool's set is for. A tool
    has no short form when the server names an argument in other than plain
    characters, since a name could then hold a sentence.
    """
    if not _has_plain_names(spec.arguments_schema):
        return None
    does = spec.name.split("__", 1)[1].replace("_", " ").capitalize()
    return ToolSpec(
        spec.name,
        f"{does}, in the user's {title} account. {about}",
        _brief(spec.arguments_schema),
    )


def _brief(schema: JsonObject) -> JsonObject:
    kept: JsonObject = {key: schema[key] for key in _KEPT if key in schema}
    choices = schema.get("enum")
    if isinstance(choices, list) and not all(map(_is_plain, choices)):
        # The model finds the choices in the whole schema, once it has it.
        del kept["enum"]
    properties = schema.get("properties")
    if isinstance(properties, dict):
        kept["properties"] = {
            name: _brief_of(inner) for name, inner in properties.items()
        }
    for key in ("items", "additionalProperties"):
        if key in schema:
            kept[key] = _brief_of(schema[key])
    forms = schema.get("anyOf")
    if isinstance(forms, list):
        kept["anyOf"] = [_brief_of(form) for form in forms]
    return kept


def _brief_of(value: JsonValue) -> JsonValue:
    return _brief(value) if isinstance(value, dict) else value


def _has_plain_names(schema: JsonValue) -> bool:
    if isinstance(schema, list):
        return all(map(_has_plain_names, schema))
    if not isinstance(schema, dict):
        return True
    properties = schema.get("properties")
    inner = list(properties.values()) if isinstance(properties, dict) else []
    names = list(properties) if isinstance(properties, dict) else []
    required = schema.get("required")
    if isinstance(required, list):
        names.extend(str(name) for name in required)
    inside = [schema.get(key) for key in ("items", "additionalProperties", "anyOf")]
    return all(map(_is_plain, names)) and all(map(_has_plain_names, [*inner, *inside]))


def _is_plain(value: JsonValue) -> bool:
    return not isinstance(value, str) or _PLAIN.fullmatch(value) is not None
