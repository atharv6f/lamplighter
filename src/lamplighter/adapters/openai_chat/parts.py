"""Translates between message parts and the messages of the chat completions format."""

from lamplighter.adapters.wire_calls import arguments_text, to_bytes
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


def render_request(model: str, request: ModelRequest) -> bytes:
    """Give the bytes of a streamed chat completions call. Same request, same bytes."""
    body = prompt(model, request)
    body["max_tokens"] = request.max_output
    body["stream"] = True
    body["stream_options"] = {"include_usage": True}
    return to_bytes(body)


def prompt(model: str, request: ModelRequest) -> dict[str, JsonValue]:
    """Give the model, the messages and the tools of a request, as the wire has them."""
    messages: list[JsonValue] = []
    if request.system:
        # Many chat templates take one system message, and only first.
        messages.append({"role": "system", "content": "\n\n".join(request.system)})
    for message in request.messages:
        messages += _messages(message)
    body: dict[str, JsonValue] = {"model": model, "messages": messages}
    if request.tools:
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
            "function": {"name": p.name, "arguments": arguments_text(p)},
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


def reasoning_part(text: str, field: str) -> ReasoningPart:
    """Wrap reasoning text, noting which field it came in."""
    return ReasoningPart(text=text, made_by=ADAPTER, opaque={"field": field})
