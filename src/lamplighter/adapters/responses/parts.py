"""Translates between message parts and the items of the Responses API."""

from typing import Any

from lamplighter.adapters.request_images import (
    LoadedImages,
    result_words,
    words_and_images,
)
from lamplighter.adapters.responses.provider import Provider
from lamplighter.adapters.wire_calls import arguments_text, to_bytes
from lamplighter.adapters.wire_json import (
    as_object,
    list_or_empty,
    object_or_empty,
    text_in,
)
from lamplighter.ports import (
    ImagePart,
    JsonValue,
    Message,
    ModelRequest,
    Part,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    ToolSpec,
)


def render_request(
    provider: Provider, model: str, request: ModelRequest, images: LoadedImages
) -> bytes:
    """Give the bytes of a streamed call. The same request gives the same bytes."""
    return to_bytes(_streamed(provider, model, request, images))


def render_asking_summary(
    provider: Provider, model: str, request: ModelRequest, images: LoadedImages
) -> bytes:
    """Give the bytes of a streamed call that asks for a summary of the thinking.

    https://developers.openai.com/api/docs/guides/reasoning
    """
    body = _streamed(provider, model, request, images)
    body["reasoning"] = {**object_or_empty(body.get("reasoning")), "summary": "auto"}
    return to_bytes(body)


def _streamed(
    provider: Provider, model: str, request: ModelRequest, images: LoadedImages
) -> dict[str, JsonValue]:
    body = prompt(provider, model, request, images)
    if provider.capped:
        body["max_output_tokens"] = request.max_output
    body["stream"] = True
    # The provider keeps no copy of the conversation. The reasoning then has
    # to come back sealed in the reply, so the next request can carry it.
    body["store"] = False
    body["include"] = ["reasoning.encrypted_content"]
    if request.effort is not None:
        body["reasoning"] = {"effort": request.effort}
    body.update(provider.extra)
    return body


def prompt(
    provider: Provider, model: str, request: ModelRequest, images: LoadedImages
) -> dict[str, JsonValue]:
    """Give the model, the items and the tools of a request, as the wire has them."""
    items: list[JsonValue] = [
        _message(provider.system_role, text) for text in request.system
    ]
    for message in request.messages:
        items += _items(provider, model, message, images)
    body: dict[str, JsonValue] = {"model": model, "input": items}
    if request.tools:
        body["tools"] = _tools(provider, request.tools)
    return body


def _tools(provider: Provider, tools: tuple[ToolSpec, ...]) -> list[JsonValue]:
    each: list[JsonValue] = [
        {
            "type": "function",
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.arguments_schema,
            # Strict mode refuses a schema with an optional field.
            "strict": False,
        }
        for tool in tools
    ]
    if provider.tool_group is None:
        return each
    group: JsonValue = {
        "type": "namespace",
        "name": provider.tool_group,
        "description": "The tools of this chat.",
        "tools": each,
    }
    return [group]


def reasoning_part(
    provider: Provider, model: str, item: dict[str, Any]
) -> ReasoningPart:
    """Wrap a reasoning item, whole, so the same model can be sent it back."""
    shown = [
        *list_or_empty(item.get("summary")),
        *list_or_empty(item.get("content")),
    ]
    text = "\n\n".join(text_in(as_object(piece), "text") for piece in shown)
    # `status` and empty fields come in a reply and are refused in a request.
    kept = {k: v for k, v in item.items() if v is not None and k != "status"}
    return ReasoningPart(
        text=text, made_by=provider.name, opaque={"model": model, "item": kept}
    )


def _message(role: str, content: JsonValue) -> dict[str, JsonValue]:
    return {"type": "message", "role": role, "content": content}


def _items(
    provider: Provider, model: str, message: Message, images: LoadedImages
) -> list[JsonValue]:
    if message.role == "user":
        return _user_items(message, images)
    called = any(isinstance(part, ToolCallPart) for part in message.parts)
    items: list[JsonValue] = []
    for part in _without_loose_reasoning(message.parts):
        match part:
            case TextPart():
                # The API asks for the phase back on every message of the
                # model's: words before a tool call are not its answer.
                phase = "commentary" if called else "final_answer"
                items.append({**_message("assistant", part.text), "phase": phase})
            case ToolCallPart():
                items.append(_call(provider, part))
            case ReasoningPart() if (
                part.made_by == provider.name and part.opaque["model"] == model
            ):
                # Sealed reasoning opens only for the model that wrote it.
                items.append(part.opaque["item"])
            case _:
                pass
    return items


def _call(provider: Provider, part: ToolCallPart) -> dict[str, JsonValue]:
    call: dict[str, JsonValue] = {
        "type": "function_call",
        "call_id": part.id,
        "name": part.name,
        "arguments": arguments_text(part),
    }
    if provider.tool_group is not None:
        # A call of a tool in a group is refused without the group's name.
        call["namespace"] = provider.tool_group
    return call


def _without_loose_reasoning(parts: tuple[Part, ...]) -> tuple[Part, ...]:
    # The API refuses reasoning that nothing follows, which is what a reply
    # cut off while the model was thinking ends with.
    while parts and isinstance(parts[-1], ReasoningPart):
        parts = parts[:-1]
    return parts


def _user_items(message: Message, images: LoadedImages) -> list[JsonValue]:
    items: list[JsonValue] = [
        {
            "type": "function_call_output",
            "call_id": part.call_id,
            "output": result_words(part),
        }
        for part in message.parts
        if isinstance(part, ToolResultPart)
    ]
    match words_and_images(message):
        case [] | [""]:
            pass
        case [str() as text]:
            items.append(_message("user", text))
        case pieces:
            shown = [_piece(piece, images) for piece in pieces]
            items.append(_message("user", shown))
    return items


def _piece(piece: str | ImagePart, images: LoadedImages) -> JsonValue:
    if isinstance(piece, str):
        return {"type": "input_text", "text": piece}
    # With no `detail`, OpenAI's newest models take the image at its own size.
    data = images[piece.handle.sha256]
    url = f"data:{piece.handle.media_type};base64,{data}"
    return {"type": "input_image", "image_url": url}
