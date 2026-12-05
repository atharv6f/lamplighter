"""The recipe that makes up for a connector change: one call of another tool."""

from collections.abc import Mapping
from typing import Any, cast

from lamplighter.adapters.mcp_wire import parsed
from lamplighter.ports import JsonObject, JsonValue, UndoRule

# The recipe of a change whose row has an undo, when this call's result
# did not hold what the undo needs, so the undo plan can say why.
RESULT_LACKS_UNDO: JsonObject = {"kind": "result_lacks_undo", "v": 1}


def recipe(
    server: str, undo: UndoRule, sent: JsonObject, result: Mapping[str, Any]
) -> JsonObject:
    """Give the undo call's recipe, or `RESULT_LACKS_UNDO`.

    The undo's arguments are its fixed values, the values of the call's
    arguments as sent, the values its pointers find in the result's
    structure, and the lists gathered from the items of a list there. A
    value that is not there leaves no recipe: an optional argument the
    call did not send, a pointer that finds nothing, an empty list or an
    item without the value, or no structure when a pointer needs it.
    """
    arguments: dict[str, JsonValue] = dict(undo.fixed)
    for name, original in undo.from_arguments.items():
        if original not in sent:
            return RESULT_LACKS_UNDO
        arguments[name] = sent[original]
    if not (undo.from_result or undo.from_result_items):
        return _made(server, undo, arguments)
    held = _structure(result)
    if held is None:
        return RESULT_LACKS_UNDO
    for name, pointer in undo.from_result.items():
        found = pointed(held[0], pointer)
        if found is None:
            return RESULT_LACKS_UNDO
        arguments[name] = found[0]
    for name, (at, inner) in undo.from_result_items.items():
        gathered = _gathered(held[0], at, inner)
        if gathered is None:
            return RESULT_LACKS_UNDO
        arguments[name] = gathered
    return _made(server, undo, arguments)


def _structure(result: Mapping[str, Any]) -> tuple[JsonValue] | None:
    # The result's `structuredContent`, which may be `null`. Absent is not
    # `null`: the empty pointer would find the absence itself. A server
    # that gives none may write its structure as text: the JSON object of
    # its one text block, the copy MCP asks a server to send beside
    # `structuredContent` for clients that read text only.
    if "structuredContent" in result:
        return (cast(JsonValue, result["structuredContent"]),)
    content = result.get("content")
    if not isinstance(content, list) or len(cast(list[object], content)) != 1:
        return None
    block = cast(list[object], content)[0]
    if not isinstance(block, dict):
        return None
    words = cast(dict[str, object], block)
    if words.get("type") != "text" or not isinstance(words.get("text"), str):
        return None
    try:
        found = parsed(cast(str, words["text"]))
    except (ValueError, RecursionError):
        return None
    return (cast(JsonValue, found),) if isinstance(found, dict) else None


def _gathered(held: JsonValue, at: str, inner: str) -> list[JsonValue] | None:
    # Every item must hold the value, or the undo would leave some behind.
    found = pointed(held, at)
    if found is None or not isinstance(found[0], list) or not found[0]:
        return None
    gathered: list[JsonValue] = []
    for item in found[0]:
        value = pointed(item, inner)
        if value is None:
            return None
        gathered.append(value[0])
    return gathered


def _made(server: str, undo: UndoRule, arguments: JsonObject) -> JsonObject:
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
