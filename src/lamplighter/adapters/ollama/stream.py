"""Turns the lines of one of Ollama's streamed replies into model events."""

import json
from collections.abc import Sequence
from typing import Any, Literal

from lamplighter.adapters.ollama.errors import failure, failure_for_error
from lamplighter.adapters.ollama.parts import reasoning_part
from lamplighter.adapters.sse import SseEvent
from lamplighter.adapters.wire_calls import call_id, tool_call_part, wrote_markup
from lamplighter.adapters.wire_json import (
    Unreadable,
    as_object,
    list_or_empty,
    object_or_empty,
    parse_object,
    text_in,
    whole_or_none,
)
from lamplighter.ports import (
    ErrorEvent,
    Failure,
    ModelEvent,
    ReasoningEvent,
    ReasoningTextEvent,
    StopEvent,
    StopReason,
    TextEvent,
    ToolCallEvent,
    Usage,
    UsageEvent,
)

_REASONS: dict[str, StopReason] = {"stop": "end", "length": "max_output"}
# A stream error comes with no status of its own.
_STREAM_ERROR_STATUS = 500


class ReplyAssembler:
    """Takes the lines of one stream in order and gives the model events they make."""

    def __init__(
        self, body: bytes, has_tools: bool, call_markers: Sequence[str]
    ) -> None:
        """Start with nothing received.

        `body` is the request's bytes, for made ids. `has_tools` says
        whether the request offered tools, and `call_markers` are texts only
        a call in a model's own markup holds, as `wrote_markup` reads them.
        """
        self.finished = False
        self._body = body
        self._has_tools = has_tools
        self._markers = tuple(call_markers)
        self._model: str | None = None
        self._open: Literal["text", "reasoning"] | None = None
        self._parts = 0
        self._thinking = ""
        self._text = ""
        self._ids: set[str] = set()

    def feed(self, event: SseEvent) -> list[ModelEvent]:
        """Take one line of the stream and give the model events it completes."""
        if self.finished:
            return []
        try:
            return self._handle(parse_object(event.data))
        except Unreadable as problem:
            return self.fail(failure("transient", {"unreadable": str(problem)}))

    def end_of_stream(self) -> list[ModelEvent]:
        """Say the body is over. One whose last line never came has failed."""
        detail = "the stream ended before it said the reply was complete"
        return self.fail(failure("transient", {"unreadable": detail}))

    def fail(self, why: Failure) -> list[ModelEvent]:
        """End the reply with a failure."""
        if self.finished:
            return []
        self.finished = True
        return [ErrorEvent(failure=why, model_reported=self._model, skipped=0)]

    def _handle(self, data: dict[str, Any]) -> list[ModelEvent]:
        if "error" in data:
            return self.fail(failure_for_error(_STREAM_ERROR_STATUS, data["error"]))
        model = data.get("model")
        if isinstance(model, str):
            self._model = model
        events = self._message(object_or_empty(data.get("message")))
        return [*events, *self._end(data)] if data.get("done") is True else events

    def _message(self, message: dict[str, Any]) -> list[ModelEvent]:
        # One line holds what the model wrote in this order.
        events: list[ModelEvent] = []
        thinking = message.get("thinking")
        if isinstance(thinking, str) and thinking:
            events += self._into("reasoning")
            self._thinking += thinking
            events.append(ReasoningTextEvent(index=self._parts - 1, text=thinking))
        text = message.get("content")
        if isinstance(text, str) and text:
            events += self._into("text")
            self._text += text
            events.append(TextEvent(index=self._parts - 1, text=text))
        for call in list_or_empty(message.get("tool_calls")):
            events += self._into(None)
            events.append(self._call(as_object(call)))
        return events

    def _into(self, kind: Literal["text", "reasoning"] | None) -> list[ModelEvent]:
        """Open a part of this kind, if none is open, and close the one before.

        None closes the open part and opens no other: a call comes whole.
        """
        if kind is not None and kind == self._open:
            return []
        closed: list[ModelEvent] = []
        if self._open == "reasoning":
            part = reasoning_part(self._thinking)
            closed.append(ReasoningEvent(index=self._parts - 1, part=part))
            self._thinking = ""
        self._open = kind
        if kind is not None:
            self._parts += 1
        return closed

    def _call(self, call: dict[str, Any]) -> ToolCallEvent:
        function = as_object(call.get("function"))
        # A version too old to give a call an id gives none.
        made = call_id(call.get("id"), self._ids, self._body, len(self._ids) + 1)
        self._ids.add(made)
        arguments = json.dumps(function.get("arguments", {}), ensure_ascii=False)
        part = tool_call_part(made, text_in(function, "name"), arguments)
        self._parts += 1
        return ToolCallEvent(index=self._parts - 1, part=part)

    def _end(self, data: dict[str, Any]) -> list[ModelEvent]:
        closed = self._into(None)
        if wrote_markup(self._text, self._markers, self._has_tools):
            return self.fail(failure("transient", {"model_output": "call_markup"}))
        self.finished = True
        said = data.get("done_reason")
        reason = said if isinstance(said, str) else ""
        stop: StopReason = _REASONS.get(reason, "other")
        if stop == "end" and self._ids:
            # It says "stop" for a reply that made calls too.
            stop = "tool_calls"
        return [
            *closed,
            UsageEvent(_usage(data)),
            StopEvent(
                reason=stop,
                provider_reason=reason,
                model_reported=self._model,
                skipped=0,
            ),
        ]


def _usage(data: dict[str, Any]) -> Usage:
    # The prompt's count holds the tokens read from the cache. A version
    # too old to say how many those were leaves the split unknown.
    prompt = whole_or_none(data, "prompt_eval_count")
    read = whole_or_none(data, "prompt_eval_cached_count")
    output = whole_or_none(data, "eval_count")
    if prompt is None or read is None:
        return Usage(None, None, None, output)
    return Usage(prompt - read, read, 0, output)
