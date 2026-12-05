"""Translates between message parts and the messages of the chat completions format."""

import hashlib
import json
import re
from typing import Any, cast

from lamplighter.ports import (
    JsonValue,
    Message,
    ModelRequest,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
)

ADAPTER = "openai_chat"
# The ids Anthropic's API accepts. A local model's calls may later be sent to
# Anthropic after an escalation, so every id this adapter gives must pass there.
_SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def render_request(model: str, request: ModelRequest) -> bytes:
    """Give the bytes of a streamed chat completions call. Same request, same bytes."""
    body = prompt(model, request)
    body["max_tokens"] = request.max_output
    body["stream"] = True
    body["stream_options"] = {"include_usage": True}
    return to_bytes(body)


def to_bytes(body: dict[str, JsonValue]) -> bytes:
    """Write a body with sorted keys and no spaces: the same body, the same bytes."""
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return text.encode("utf-8")


def prompt(model: str, request: ModelRequest) -> dict[str, JsonValue]:
    """Give the model, the messages and the tools of a request, as the wire has them."""
    messages: list[JsonValue] = []
    if request.system:
        # Many chat templates take one system message, and only first.
        messages.append({"role": "system", "content": "\n\n".join(request.system)})
    for message in request.messages:
        messages += _messages(message)
    body: dict[str, JsonValue] = {"model": model, "messages": messages}
    # llama.cpp still shows the tools and their call format to the model when
    # told `"tool_choice": "none"`, and only stops reading calls, so a model
    # may still write a call as text. A request with no tools shows neither.
    if request.tools and request.calls_allowed:
        body["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.arguments_schema,
                },
            }
            for tool in request.tools
        ]
    if not request.reasoning_allowed:
        # The chat template reads this per request; Qwen's then writes an
        # empty thinking block and the reply starts with its text. A
        # template that has no such switch leaves it unread.
        body["chat_template_kwargs"] = {"enable_thinking": False}
    return body


def _messages(message: Message) -> list[JsonValue]:
    if message.role == "user":
        return _user_messages(message)
    text = "".join(p.text for p in message.parts if isinstance(p, TextPart))
    out: dict[str, JsonValue] = {"role": "assistant", "content": text}
    calls: list[JsonValue] = [
        {
            "id": p.id,
            "type": "function",
            "function": {"name": p.name, "arguments": _arguments_text(p)},
        }
        for p in message.parts
        if isinstance(p, ToolCallPart)
    ]
    if calls:
        out["tool_calls"] = calls
    # Sent back in the field it came in, which is the one this server reads.
    # A reply that thought again between its calls has a part for each
    # stretch, and they go back joined in order, as the text parts do.
    reasoning: dict[str, str] = {}
    for part in message.parts:
        if isinstance(part, ReasoningPart) and part.made_by == ADAPTER:
            field = str(part.opaque["field"])
            reasoning[field] = reasoning.get(field, "") + part.text
    out.update(reasoning)
    return [out]


def _arguments_text(call: ToolCallPart) -> str:
    # Arguments that did not parse go back as an empty object. llama.cpp
    # refuses every request whose history holds arguments that are not JSON,
    # so sending the text back would break the session for good. The tool
    # result that follows already says they did not parse.
    if call.arguments is None:
        return "{}"
    return json.dumps(call.arguments, sort_keys=True, ensure_ascii=False)


def _user_messages(message: Message) -> list[JsonValue]:
    out: list[JsonValue] = []
    texts: list[str] = []
    for part in message.parts:
        if isinstance(part, ToolResultPart):
            out.append(
                {"role": "tool", "tool_call_id": part.call_id, "content": part.text}
            )
        elif isinstance(part, TextPart):
            texts.append(part.text)
    if texts:
        out.append({"role": "user", "content": "\n\n".join(texts)})
    return out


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


def reasoning_part(text: str, field: str) -> ReasoningPart:
    """Wrap reasoning text, noting which field it came in."""
    return ReasoningPart(text=text, made_by=ADAPTER, opaque={"field": field})
