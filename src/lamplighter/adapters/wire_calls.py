"""Builds a tool call from what a provider of OpenAI's formats sends for one."""

import hashlib
import json
import re
from typing import Any, cast

from lamplighter.ports import ToolCallPart

# The ids Anthropic's API accepts. A run may later move to a model there, so
# every id an adapter gives must pass there.
_SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def call_id(given: object, taken: set[str], body: bytes, place: int) -> str:
    """Give the server's id if any API would take it and it is new, else a made one.

    `taken` holds the ids of the reply's earlier calls. The made id is
    `call_`, the first 24 hex characters of the SHA-256 of the request's
    bytes, `_` and the call's place in the reply from 1, so the same request
    and reply give the same id.
    """
    if isinstance(given, str) and _SAFE_ID.fullmatch(given) and given not in taken:
        return given
    digest = hashlib.sha256(body).hexdigest()[:24]
    return f"call_{digest}_{place}"


def tool_call_part(call: str, name: str, arguments_text: str) -> ToolCallPart:
    """Build a tool call from the argument text, keeping text that is not an object."""
    try:
        arguments = json.loads(arguments_text or "{}")
    except json.JSONDecodeError as problem:
        why = f"not JSON: {problem.msg}"
        return ToolCallPart(call, name, None, arguments_text, why)
    if not isinstance(arguments, dict):
        return ToolCallPart(call, name, None, arguments_text, "not a JSON object")
    return ToolCallPart(call, name, cast(dict[str, Any], arguments))


def arguments_text(call: ToolCallPart) -> str:
    """Give a call's arguments as the JSON text a request's history holds them in.

    Arguments that did not parse go back as an empty object. A server may
    refuse every request whose history holds arguments that are not JSON,
    so sending the text back would break the session for good. The tool
    result that follows already says they did not parse.
    """
    if call.arguments is None:
        return "{}"
    return json.dumps(call.arguments, sort_keys=True, ensure_ascii=False)


def to_bytes(body: dict[str, Any]) -> bytes:
    """Write a body with sorted keys and no spaces: the same body, the same bytes."""
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return text.encode("utf-8")
