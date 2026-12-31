"""The name of a tool call that the harness looked up, from its saved events. Pure."""

from collections.abc import Mapping, Sequence
from typing import cast

from lamplighter.ports import Event, JsonObject

# The answers the harness gives only once it has found the tool and checked
# the arguments: a result with no harness word is the tool's own.
_FOUND_FIRST = (
    None,
    "arguments_invalid",
    "denied",
    "declined",
    "expired",
    "superseded",
    "late_yes",
    "shadow_skipped",
    "put_aside",
    "sub_run_cannot_ask",
)


def vetted_tool_name(
    intents: Sequence[Event], result: Event, reply: Event | None
) -> str | None:
    """Give a tool call's name when the harness looked the tool up, or None.

    The model writes a call's name, and a model can be made to write
    anything. An intent is written only for a tool the harness found. With
    no intent, the harness looked the tool up before it answered when the
    result has no harness word, the word `arguments_invalid`, one of the
    seven words of a decision or a question, or `sub_run_cannot_ask`, which
    follows a decision. The name is taken from the reply only when exactly
    one call of it has the id.
    A message that sets a question aside answers every open call of the
    reply `superseded`, and the harness had looked up only the one that
    asked, so a `superseded` result names its call only when it holds its
    question's id.
    """
    if intents:
        return _text(intents[-1].payload, "name")
    harness = _text(result.payload, "harness")
    if harness not in _FOUND_FIRST or reply is None:
        return None
    if harness == "superseded" and "approval_id" not in result.payload:
        return None
    call_id = _text(result.payload, "call_id")
    named = [part for part in reply_tool_calls(reply) if part.get("id") == call_id]
    if len(named) != 1:
        return None
    name = named[0].get("name")
    return name if isinstance(name, str) else None


def reply_tool_calls(reply: Event) -> list[JsonObject]:
    """Give the tool calls of a saved reply, as saved."""
    message = reply.payload.get("message")
    if not isinstance(message, Mapping):
        return []
    parts = cast(JsonObject, message).get("parts")
    if not isinstance(parts, list):
        return []
    return [
        part
        for part in parts
        if isinstance(part, dict) and part.get("kind") == "tool_call"
    ]


def _text(payload: JsonObject, key: str) -> str | None:
    value = payload.get(key)
    return value if isinstance(value, str) else None
