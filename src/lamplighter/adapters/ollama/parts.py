"""Translates between message parts and the messages of Ollama's chat API."""

import json

from lamplighter.adapters.request_images import LoadedImages
from lamplighter.adapters.wire_calls import arguments_text, to_bytes
from lamplighter.ports import (
    ImagePart,
    JsonValue,
    Message,
    ModelRequest,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
)

ADAPTER = "ollama"


def render_request(
    model: str, window: int, request: ModelRequest, images: LoadedImages
) -> bytes:
    """Give the bytes of a streamed chat call. Same request, same bytes.

    Ollama loads a model with the window its first request asks for, which
    is small unless asked, so each request names the profile's. Told
    nothing else, it also drops the oldest messages of a prompt that does
    not fit, and says nothing of it: both ways it does so are turned off.
    """
    body: dict[str, JsonValue] = {
        "model": model,
        "messages": _all_messages(request, images),
        "stream": True,
        "truncate": False,
        "shift": False,
        "options": {"num_ctx": window, "num_predict": request.max_output},
    }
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
    if request.effort is not None:
        # A model that cannot think takes False too. Asking one to think is
        # refused, so a request that leaves it to the model says nothing.
        body["think"] = False if request.effort == "none" else request.effort
    return to_bytes(body)


def _all_messages(request: ModelRequest, images: LoadedImages) -> list[JsonValue]:
    messages: list[JsonValue] = []
    if request.system:
        # Many chat templates take one system message, and only first.
        messages.append({"role": "system", "content": "\n\n".join(request.system)})
    # A tool's result goes back with the name of the tool as well as the
    # call's id: which of the two is read depends on the model's template.
    names: dict[str, str] = {}
    for message in request.messages:
        for part in message.parts:
            if isinstance(part, ToolCallPart):
                names[part.id] = part.name
        if message.role == "user":
            messages += _user_messages(message, names, images)
        else:
            messages.append(_reply(message))
    return messages


def _reply(message: Message) -> JsonValue:
    text = "".join(p.text for p in message.parts if isinstance(p, TextPart))
    out: dict[str, JsonValue] = {"role": "assistant", "content": text}
    calls: list[JsonValue] = [
        {
            "id": part.id,
            "function": {
                "name": part.name,
                "arguments": json.loads(arguments_text(part)),
            },
        }
        for part in message.parts
        if isinstance(part, ToolCallPart)
    ]
    if calls:
        out["tool_calls"] = calls
    thinking = "".join(
        part.text
        for part in message.parts
        if isinstance(part, ReasoningPart) and part.made_by == ADAPTER
    )
    if thinking:
        out["thinking"] = thinking
    return out


def _user_messages(
    message: Message, names: dict[str, str], images: LoadedImages
) -> list[JsonValue]:
    out: list[JsonValue] = []
    texts: list[str] = []
    shown: list[JsonValue] = []
    for part in message.parts:
        if isinstance(part, ToolResultPart):
            result: dict[str, JsonValue] = {
                "role": "tool",
                "tool_call_id": part.call_id,
                "content": part.text,
            }
            if part.call_id in names:
                result["tool_name"] = names[part.call_id]
            out.append(result)
        elif isinstance(part, TextPart):
            texts.append(part.text)
        elif isinstance(part, ImagePart):
            shown.append(images[part.handle.sha256])
    if texts or shown:
        said: dict[str, JsonValue] = {"role": "user", "content": "\n\n".join(texts)}
        if shown:
            # The format has no place for an image inside the text. The text
            # numbers its images, and they go in that order.
            said["images"] = shown
        out.append(said)
    return out


def reasoning_part(text: str) -> ReasoningPart:
    """Wrap the text a model thought in."""
    return ReasoningPart(text=text, made_by=ADAPTER, opaque={})
