"""Writes made-up streams in the format of the Responses API."""

import json
from typing import Any

from lamplighter.adapters import ScriptedBreak, ScriptedReply
from lamplighter.adapters.responses import Provider
from lamplighter.ports import ReasoningPart, TextPart, ToolCallPart, Usage

MODEL = "made-up-gpt"
# The provider's error for each kind of failure, as it sends it in a stream.
CODE = {
    "transient": "server_error",
    "throttled": "rate_limit_exceeded",
    "invalid_input": "invalid_prompt",
}


def event(name: str, **fields: Any) -> bytes:
    """Write one event of a stream."""
    data = json.dumps({"type": name, **fields})
    return f"event: {name}\ndata: {data}\n\n".encode()


def reasoning_item(text: str = "The list is in list.txt.") -> dict[str, Any]:
    """Give a finished reasoning item as the provider sends it."""
    return {
        "id": "rs_made_up",
        "type": "reasoning",
        "summary": [{"type": "summary_text", "text": text}],
        "content": None,
        "encrypted_content": "c2VhbGVk",
        "status": "completed",
    }


def own_reasoning(provider: Provider) -> ReasoningPart:
    """Give the part the adapter makes of `reasoning_item`."""
    item = reasoning_item()
    del item["status"], item["content"]
    return ReasoningPart(
        text="The list is in list.txt.",
        made_by=provider.name,
        opaque={"model": MODEL, "item": item},
    )


def call_item(part: ToolCallPart) -> dict[str, Any]:
    """Give a finished tool call as the provider sends it."""
    raw = part.raw_arguments if part.arguments is None else json.dumps(part.arguments)
    return {
        "id": "fc_made_up",
        "type": "function_call",
        "call_id": part.id,
        "name": part.name,
        "arguments": raw,
        "status": "completed",
    }


def created() -> bytes:
    """Write the first event of a stream."""
    response = {"id": "resp_made_up", "model": MODEL, "usage": None}
    return event("response.created", response=response)


def item_done(place: int, item: dict[str, Any]) -> bytes:
    """Write the event that gives an item whole."""
    return event("response.output_item.done", output_index=place, item=item)


def text_piece(text: str, place: int = 0, content: int = 0) -> bytes:
    """Write one piece of the reply's text."""
    return event(
        "response.output_text.delta",
        output_index=place,
        content_index=content,
        delta=text,
    )


def summary_piece(text: str, place: int = 0, summary: int = 0) -> bytes:
    """Write one piece of a summary of the model's thinking."""
    return event(
        "response.reasoning_summary_text.delta",
        output_index=place,
        summary_index=summary,
        delta=text,
    )


def usage_fields(usage: Usage) -> dict[str, Any]:
    """Give the counts as the provider sends them, the cached ones in the total."""
    read, written = usage.cache_read or 0, usage.cache_write or 0
    return {
        "input_tokens": (usage.input_uncached or 0) + read + written,
        "input_tokens_details": {"cached_tokens": read, "cache_write_tokens": written},
        "output_tokens": usage.output,
        "output_tokens_details": {"reasoning_tokens": 0},
    }


def ended(why: str | None = None, usage: Usage | None = None) -> bytes:
    """Write the last event of a reply that is whole, or that was cut off."""
    status = "completed" if why is None else "incomplete"
    response = {
        "model": MODEL,
        "status": status,
        "incomplete_details": None if why is None else {"reason": why},
        "usage": None if usage is None else usage_fields(usage),
    }
    return event(f"response.{status}", response=response)


def failed(code: str, message: str = "Made up.") -> bytes:
    """Write the last event of a reply that failed part way."""
    error = {"code": code, "message": message}
    response = {"model": MODEL, "status": "failed", "error": error, "usage": None}
    return event("response.failed", response=response)


def stream_body(turn: ScriptedReply | ScriptedBreak) -> bytes:
    """Write the whole stream of one scripted turn."""
    body = created()
    for place, part in enumerate(turn.parts):
        body += _part(place, part)
    if isinstance(turn, ScriptedBreak):
        return body + failed(CODE[turn.failure.kind])
    why = {"max_output": "max_output_tokens", "refused": "content_filter"}
    return body + ended(why.get(turn.reason), turn.usage)


def _part(place: int, part: TextPart | ToolCallPart | ReasoningPart) -> bytes:
    match part:
        case TextPart():
            pieces = [part.text[i : i + 9] for i in range(0, len(part.text), 9)]
            text = b"".join(text_piece(piece, place) for piece in pieces)
            return text + item_done(place, {"type": "message", "status": "completed"})
        case ReasoningPart():
            pieces = [part.text[i : i + 9] for i in range(0, len(part.text), 9)]
            text = b"".join(summary_piece(piece, place) for piece in pieces)
            return text + item_done(place, reasoning_item(part.text))
        case ToolCallPart():
            item = call_item(part)
            half = event("response.function_call_arguments.delta", delta="{")
            return half + item_done(place, item)
