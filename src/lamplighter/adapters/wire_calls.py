"""Builds a tool call from what a provider of OpenAI's formats sends for one."""

import hashlib
import json
import re
from collections.abc import Sequence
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
    result that follows already says they did not parse. The fields stay in
    the order the model wrote them, so what it is shown of its own calls
    never teaches it another order than its tools have.
    """
    if call.arguments is None:
        return "{}"
    return json.dumps(call.arguments, ensure_ascii=False)


def wrote_markup(text: str, markers: Sequence[str], has_tools: bool) -> bool:
    """Say whether a reply's text holds a call in the model's own markup.

    Shown as the answer, or kept as a summary, such a call is text nobody
    can use. `markers` are texts only a call in that markup holds, and
    `has_tools` says whether the request offered tools.
    """
    if has_tools:
        # The server parses every call it was offered tools for, so markup
        # anywhere in the text is a call it could not parse.
        return any(marker in text for marker in markers)
    # With no tools offered the server parses nothing, and a model that
    # carries the work on writes its next call as the template lays one
    # out, from the start of a line. Markup inside a line is text about
    # calls, as a summary of work on a chat template can hold.
    starts = tuple(markers)
    return any(line.lstrip().startswith(starts) for line in text.splitlines())


def to_bytes(body: dict[str, Any]) -> bytes:
    """Write a body with no spaces and its fields in the order they were put in.

    Never sorted. llama.cpp holds a model to a tool's schema with a grammar
    that takes the optional fields of an object only in the order the schema
    has them, so a schema sorted by name can make a right call impossible to
    write: https://github.com/ggml-org/llama.cpp/blob/b12977/common/json-schema-to-grammar.cpp#L729
    A body is always put together in the same order, so the same request
    still gives the same bytes, which every prompt cache needs.
    """
    text = json.dumps(body, separators=(",", ":"), ensure_ascii=False)
    return text.encode("utf-8")
