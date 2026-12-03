"""The recipe that makes up for a connector change: one call of another tool."""

from collections.abc import Mapping
from typing import Any, cast

from lamplighter.ports import JsonObject, JsonValue, UndoRule

# The recipe of a change whose row has an undo, when this call's result
# did not hold what the undo needs, so the undo plan can say why.
RESULT_LACKS_UNDO: JsonObject = {"kind": "result_lacks_undo", "v": 1}


def recipe(
    server: str, undo: UndoRule, sent: JsonObject, result: Mapping[str, Any]
) -> JsonObject:
    """Give the undo call's recipe, or `RESULT_LACKS_UNDO`.

    The undo's arguments are its fixed values, the values of the call's
    arguments as sent, and the values its pointers find in the result's
    `structuredContent`. A value that is not there leaves no recipe: an
    optional argument the call did not send, a pointer that finds
    nothing, or no `structuredContent` when a pointer needs it.
    """
    arguments: dict[str, JsonValue] = dict(undo.fixed)
    for name, original in undo.from_arguments.items():
        if original not in sent:
            return RESULT_LACKS_UNDO
        arguments[name] = sent[original]
    # Absent is not `null`: the empty pointer would find the absence itself.
    if undo.from_result and "structuredContent" not in result:
        return RESULT_LACKS_UNDO
    structured = result.get("structuredContent")
    for name, pointer in undo.from_result.items():
        found = pointed(structured, pointer)
        if found is None:
            return RESULT_LACKS_UNDO
        arguments[name] = found[0]
    made: JsonObject = {
        "kind": "compensate",
        "v": 1,
        "server": server,
        "tool": undo.tool,
        "arguments": arguments,
    }
    if undo.note is not None:
        made["note"] = undo.note
    return made


def pointed(value: object, pointer: str) -> tuple[JsonValue] | None:
    """Give what a JSON Pointer (RFC 6901) finds in a value, in a 1-tuple, or None.

    The tuple tells a found `null` from nothing found. A list's index is
    digits with no leading zero, and `-`, the place past its end, finds
    nothing.
    """
    if pointer == "":
        return (cast(JsonValue, value),)
    found = value
    for token in pointer[1:].split("/"):
        # The order matters: `~01` is `~1` written out, not `/`.
        key = token.replace("~1", "/").replace("~0", "~")
        if isinstance(found, dict):
            holder = cast(dict[str, object], found)
            if key not in holder:
                return None
            found = holder[key]
        elif isinstance(found, list):
            items = cast(list[object], found)
            if not _is_index(key, len(items)):
                return None
            found = items[int(key)]
        else:
            return None
    return (cast(JsonValue, found),)


def _is_index(key: str, length: int) -> bool:
    # Past 18 digits no list is that long, and int() of thousands of
    # digits raises.
    if not key.isascii() or not key.isdigit() or len(key) > 18:
        return False
    if len(key) > 1 and key.startswith("0"):
        return False
    return int(key) < length
