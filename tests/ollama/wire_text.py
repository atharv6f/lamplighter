"""Writes made-up streams of Ollama's chat API: one JSON object a line."""

import json
from typing import Any

from lamplighter.adapters import ScriptedBreak, ScriptedReply
from lamplighter.ports import ReasoningPart, TextPart, ToolCallPart, Usage

MODEL = "made-up:30b"
WIRE_REASON = {"end": "stop", "tool_calls": "stop", "max_output": "length"}


def own_reasoning() -> ReasoningPart:
    """Give a reasoning part as this adapter gives it."""
    return ReasoningPart(text="The list is in list.txt.", made_by="ollama", opaque={})


def line(message: dict[str, Any], **extra: Any) -> bytes:
    """Write one line of a stream, with this message and these other fields."""
    data = {"model": MODEL, "message": {"role": "assistant", "content": "", **message}}
    return any_line({**data, "done": False, **extra})


def any_line(data: object) -> bytes:
    """Write one line holding this JSON value."""
    return f"{json.dumps(data)}\n".encode()


def last(reason: str = "stop", counts: dict[str, int] | None = None) -> bytes:
    """Write the line that ends a reply."""
    return line({}, done=True, done_reason=reason, **(counts or {}))


def error_body(text: str = "a made-up problem") -> bytes:
    """Write an error, as a whole body or as a line of a stream."""
    return any_line({"error": text})


def call(name: str, arguments: object, given: str | None = "call_1") -> dict[str, Any]:
    """Write one tool call, whole, as a message holds it."""
    out: dict[str, Any] = {"function": {"name": name, "arguments": arguments}}
    return out if given is None else {"id": given, **out}


def _cut(text: str, size: int) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)]


def _part(part: TextPart | ToolCallPart | ReasoningPart) -> bytes:
    match part:
        case TextPart():
            return b"".join(line({"content": piece}) for piece in _cut(part.text, 9))
        case ReasoningPart():
            return b"".join(line({"thinking": piece}) for piece in _cut(part.text, 5))
        case ToolCallPart():
            return line({"tool_calls": [call(part.name, part.arguments, part.id)]})


def counts_of(usage: Usage | None) -> dict[str, int]:
    """Give the counts the last line holds for this usage."""
    if usage is None:
        return {}
    cached = usage.cache_read or 0
    prompt = (usage.input_uncached or 0) + cached + (usage.cache_write or 0)
    return {
        "prompt_eval_count": prompt,
        "prompt_eval_cached_count": cached,
        "eval_count": usage.output or 0,
    }


def stream_body(turn: ScriptedReply | ScriptedBreak) -> bytes:
    """Write the whole body Ollama would send for one turn."""
    body = b"".join(_part(part) for part in turn.parts)
    if isinstance(turn, ScriptedBreak):
        return body + error_body()
    return body + last(WIRE_REASON[turn.reason], counts_of(turn.usage))
