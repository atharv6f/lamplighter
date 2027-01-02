"""Translates between message parts and the messages of the chat completions format."""

from dataclasses import replace
from typing import TypeIs

from lamplighter.adapters.openai_chat.sent_form import with_sent_form
from lamplighter.adapters.request_images import (
    LoadedImages,
    result_words,
    words_and_images,
)
from lamplighter.adapters.wire_calls import arguments_text, to_bytes
from lamplighter.ports import (
    ImagePart,
    JsonObject,
    JsonValue,
    Message,
    ModelRequest,
    Part,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
)

ADAPTER = "openai_chat"
# The field Mistral has its thinking in: a kind of piece inside `content`.
THINKING = "thinking"


def render_request(model: str, request: ModelRequest, images: LoadedImages) -> bytes:
    """Give the bytes of a streamed chat completions call. Same request, same bytes."""
    return to_bytes(prompt(model, request, images) | streamed(request.max_output))


def streamed(max_output: int) -> dict[str, JsonValue]:
    """Give the fields that ask for a stream, with its token counts at the end."""
    return {
        "max_tokens": max_output,
        "stream": True,
        "stream_options": {"include_usage": True},
    }


def prompt(
    model: str, request: ModelRequest, images: LoadedImages
) -> dict[str, JsonValue]:
    """Give the prompt of a request to a server on this Mac."""
    request = replace(request, tools=tuple(map(with_sent_form, request.tools)))
    body = conversation(model, request, images, ADAPTER)
    if request.effort == "none":
        # The chat template reads this per request; Qwen's then writes an
        # empty thinking block and the reply starts with its text. A
        # template that has no such switch leaves it unread.
        body["chat_template_kwargs"] = {"enable_thinking": False}
    elif request.effort is not None:
        # Newer servers read the first and older ones only the second.
        body["reasoning_effort"] = request.effort
        body["chat_template_kwargs"] = {"reasoning_effort": request.effort}
    return body


def conversation(
    model: str, request: ModelRequest, images: LoadedImages, made_by: str
) -> dict[str, JsonValue]:
    """Give the model, the messages and the tools of a request, as the wire has them.

    Only the reasoning that `made_by` made goes in.
    """
    messages: list[JsonValue] = []
    if request.system:
        # Many chat templates take one system message, and only first.
        messages.append({"role": "system", "content": "\n\n".join(request.system)})
    for message in request.messages:
        messages += _messages(message, images, model, made_by)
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
    return body


def _messages(
    message: Message, images: LoadedImages, model: str, made_by: str
) -> list[JsonValue]:
    if message.role == "user":
        return _user_messages(message, images)
    text = "".join(p.text for p in message.parts if isinstance(p, TextPart))
    out: dict[str, JsonValue] = {"role": "assistant", "content": text}
    own = [p for p in message.parts if _is_reasoning_of(p, made_by)]
    signed = _signatures(own, model)
    calls: list[JsonValue] = [
        {
            "id": p.id,
            "type": "function",
            "function": {"name": p.name, "arguments": arguments_text(p)},
            **signed.get(p.id, {}),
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
    for part in own:
        if "field" in part.opaque:
            field = str(part.opaque["field"])
            reasoning[field] = reasoning.get(field, "") + part.text
    thinking = reasoning.pop(THINKING, None)
    if thinking is not None:
        out["content"] = _with_thinking(thinking, text)
    out.update(reasoning)
    return [out]


def _is_reasoning_of(part: Part, made_by: str) -> TypeIs[ReasoningPart]:
    return isinstance(part, ReasoningPart) and part.made_by == made_by


def _signatures(own: list[ReasoningPart], model: str) -> dict[str, JsonObject]:
    """Give what the server signed each call with, by the call's id.

    A signature opens only for the model that made it.
    """
    return {
        str(part.opaque["call_id"]): {"extra_content": part.opaque["extra_content"]}
        for part in own
        if "extra_content" in part.opaque and part.opaque["model"] == model
    }


def _with_thinking(thinking: str, text: str) -> list[JsonValue]:
    pieces: list[JsonValue] = [
        {"type": "thinking", "thinking": [{"type": "text", "text": thinking}]}
    ]
    if text:
        pieces.append({"type": "text", "text": text})
    return pieces


def _user_messages(message: Message, images: LoadedImages) -> list[JsonValue]:
    out: list[JsonValue] = [
        {"role": "tool", "tool_call_id": part.call_id, "content": result_words(part)}
        for part in message.parts
        if isinstance(part, ToolResultPart)
    ]
    match words_and_images(message):
        case []:
            pass
        case [str() as text]:
            out.append({"role": "user", "content": text})
        case pieces:
            shown = [_piece(piece, images) for piece in pieces]
            out.append({"role": "user", "content": shown})
    return out


def _piece(piece: str | ImagePart, images: LoadedImages) -> JsonValue:
    if isinstance(piece, str):
        return {"type": "text", "text": piece}
    kind, data = piece.handle.media_type, images[piece.handle.sha256]
    return {"type": "image_url", "image_url": {"url": f"data:{kind};base64,{data}"}}


def reasoning_part(made_by: str, text: str, field: str) -> ReasoningPart:
    """Wrap reasoning text, noting which field it came in."""
    return ReasoningPart(text=text, made_by=made_by, opaque={"field": field})


def summary_part(made_by: str, text: str) -> ReasoningPart:
    """Wrap a summary of the thinking, which the server never wants back."""
    return ReasoningPart(text=text, made_by=made_by, opaque={})


def signature_part(
    made_by: str, model: str, call_id: str, extra: JsonObject
) -> ReasoningPart:
    """Wrap what the server signed a call with, which it wants back with that call."""
    return ReasoningPart(
        text="",
        made_by=made_by,
        opaque={"call_id": call_id, "extra_content": extra, "model": model},
    )
