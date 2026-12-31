"""Gives back the arguments that a server read into an empty one before them.

Qwen's models write a call as text, with each value on lines of its own:

    <parameter=new_text>
    </parameter>
    <parameter=old_text>
    tea bags
    </parameter>

llama.cpp reads a value up to the next line end and `</parameter>`. An empty
value has no such line end left, so the server reads on to the end of the next
argument: `new_text` comes as `</parameter>`, `<parameter=old_text>` and
`tea bags`, and `old_text` is missing. When it has to be there, the server
makes the model write it once more. Run as it came, the call would write that
markup into a file. The fault is llama.cpp's issue 33752, open in
December 2026. Without it, this finds nothing to give back.

When the last argument is the empty one, the server reads the end of the call into
it. To the server the call goes on, so it makes the model write more: mostly the same
call again, and then arguments of the first one that it had left out, with a made-up
question among them.

A model can also begin its next call before it has ended a text. The server then
reads that beginning into the text, to its very end:

    - tea bags
    </think><tool_call>
    <function=end_job>
    <parameter=ending>
    done
"""

import json
import re
from collections.abc import Collection
from typing import cast

from lamplighter.ports import JsonObject, JsonValue

# The last argument can be empty too, and then nothing follows its name.
_SWALLOWED = re.compile(r"</parameter>\n<parameter=([^>\n]+)>(?:\n|\Z)")
# The end of a call at the start of a value, and the next call as far as it was read.
_ENDED = re.compile(
    r"</parameter>\n</function>\s*(?:</tool_call>\s*)?"
    r"(?:<tool_call>\s*<function=([^>\n]+)>\s*"
    r"(?:<parameter=([^>\n]+)>\n(.*))?)?\Z",
    re.DOTALL,
)
_CALL_END = "</function>"
_CALL_BEGIN = re.compile(r"<tool_call>\s*<function=([^>\n]+)>\s*(?:<parameter=|\Z)")


def runs_into_a_call(arguments: JsonObject, tools: Collection[str]) -> bool:
    """Say whether a text ends in the beginning of a call of one of `tools`.

    Nobody can say where the text was to end, so the call is for the model to write
    again. A text about such markup shows whole calls or talks of them, and stays.
    """
    texts = [value for value in arguments.values() if isinstance(value, str)]
    # Only what follows the last whole call can be one that is not ended, and
    # only one with an argument after its name, or nothing, was a call and not talk.
    begun = {
        name
        for text in texts
        for name in _CALL_BEGIN.findall(text.rpartition(_CALL_END)[2])
    }
    return not begun.isdisjoint(tools)


def as_it_ended(tool: str, raw_arguments: str) -> JsonObject | None:
    """Give the arguments a call of `tool` had where the model ended it.

    None when it did not end inside a value, or when another call began there: that
    one would be lost, and nobody would know. The model has to write both again.
    """
    pairs: list[tuple[str, JsonValue]] = []

    def keep(found: list[tuple[str, JsonValue]]) -> JsonObject:
        # Called for the outermost object last. Read as a dict, a name that comes
        # again would hide what the model wrote first.
        pairs[:] = found
        return dict(found)

    json.loads(raw_arguments or "{}", object_pairs_hook=keep)
    before: JsonObject = {}
    for name, value in pairs:
        ended = _ENDED.match(value) if isinstance(value, str) else None
        if ended is None:
            before[name] = value
            continue
        again, first, text = ended.groups()
        if again is None or (
            again == tool and (first is None or before.get(first) == text)
        ):
            return {**before, name: ""}
        return None
    return None


def give_back_swallowed(arguments: JsonObject, schema: JsonObject) -> JsonObject | None:
    """Give the arguments as the model wrote them, by the tool's own schema.

    None when an argument was written twice with two values, since nobody can
    say which was meant. Markup for an argument the tool doesn't have is left as
    it is: that is a text about such markup.
    """
    takes = cast(JsonObject, schema.get("properties", {}))
    given = dict(arguments)
    for name, value in arguments.items():
        swallowed = _swallowed_by(value)
        if not swallowed or not swallowed.keys() <= takes.keys():
            continue
        given[name] = ""
        for other, text in swallowed.items():
            read = text if _takes_text(takes[other]) else _read(text)
            if given.setdefault(other, read) != read:
                return None
    return given


def _swallowed_by(value: JsonValue) -> dict[str, str]:
    """Give the arguments inside a value. One of them can be empty too."""
    swallowed: dict[str, str] = {}
    rest = value if isinstance(value, str) else ""
    while found := _SWALLOWED.match(rest):
        rest = rest[found.end() :]
        swallowed[found[1]] = "" if _SWALLOWED.match(rest) else rest
    return swallowed


def _takes_text(schema: JsonValue) -> bool:
    """Say whether a text is a right value, so that `5` stays the text it is."""
    if not isinstance(schema, dict):
        return False
    kinds, forms = schema.get("type"), schema.get("anyOf")
    if isinstance(forms, list):
        return any(_takes_text(form) for form in forms)
    return kinds == "string" or (isinstance(kinds, list) and "string" in kinds)


def _read(text: str) -> JsonValue:
    try:
        return cast(JsonValue, json.loads(text))
    except json.JSONDecodeError:
        # Left as text, the check of the arguments says what is wrong with it.
        return text
