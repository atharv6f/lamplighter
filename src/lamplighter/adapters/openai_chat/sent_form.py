"""Gives the shorter form of a tool that a server on this Mac is sent.

Each word read before the first word of an answer costs time there. The code checks
every call against the whole form anyway.
"""

from dataclasses import replace

from lamplighter.ports import JsonObject, JsonValue, ToolSpec

# A list as long as this is bounded for safety, which is nothing to tell a model.
_NO_REAL_LIMIT = 1_000


def with_sent_form(tool: ToolSpec) -> ToolSpec:
    """Give the tool with the form that is sent, and leave the rest as it is."""
    return replace(tool, arguments_schema=_of_object(tool.arguments_schema))


def _of_object(form: JsonObject) -> JsonObject:
    return {
        key: _of_fields(value) if key == "properties" else _of_value(value)
        for key, value in form.items()
        if not _is_left_out(key, value)
    }


def _of_fields(fields: JsonValue) -> JsonValue:
    # The keys here are the names of fields, and one may be named like a rule.
    if not isinstance(fields, dict):
        return fields
    return {name: _of_value(field) for name, field in fields.items()}


def _of_value(value: JsonValue) -> JsonValue:
    if isinstance(value, dict):
        return _of_object(value)
    if isinstance(value, list):
        return [_of_value(each) for each in value]
    return value


def _is_left_out(key: str, value: JsonValue) -> bool:
    match key:
        case "additionalProperties":
            # llama.cpp lets a model write only the fields that are named, told or not.
            return value is False
        case "maxLength":
            # llama.cpp ends a text there in the middle of a word, so the model would
            # never learn that it was too long. Descriptions tell a length in words.
            return True
        case "maxItems":
            return isinstance(value, int) and value >= _NO_REAL_LIMIT
        case _:
            return False
