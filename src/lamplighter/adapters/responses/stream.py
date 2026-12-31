"""Turns the events of one Responses API stream into model events."""

import math
from typing import Any

from lamplighter.adapters.provider_errors import failure, failure_in_stream
from lamplighter.adapters.responses.parts import reasoning_part
from lamplighter.adapters.responses.provider import Provider
from lamplighter.adapters.sse import SseEvent
from lamplighter.adapters.wire_calls import call_id, tool_call_part
from lamplighter.adapters.wire_json import (
    Unreadable,
    as_object,
    object_or_empty,
    parse_object,
    text_in,
    whole_in,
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

# A dollar in micro-dollars.
_MICRO = 1_000_000
_INCOMPLETE: dict[str, StopReason] = {
    "max_output_tokens": "max_output",
    "content_filter": "refused",
}
# These events repeat what another event gives, or say only that work goes on.
_PASSED_OVER = frozenset(
    {
        "response.queued",
        "response.in_progress",
        "response.output_item.added",
        "response.content_part.added",
        "response.content_part.done",
        "response.output_text.done",
        "response.output_text.annotation.added",
        "response.refusal.done",
        "response.function_call_arguments.delta",
        "response.function_call_arguments.done",
        "response.reasoning_text.done",
        "response.reasoning_summary_part.added",
        "response.reasoning_summary_part.done",
        "response.reasoning_summary_text.done",
    }
)


class ReplyAssembler:
    """Takes the events of one stream in order and gives the model events they make.

    Once it has given a StopEvent or an ErrorEvent it is finished, and gives
    nothing more whatever it is fed.
    """

    def __init__(self, provider: Provider, asked: str, body: bytes) -> None:
        """Start with nothing received, for a call that asked for a model.

        `asked` is the model's name in the request, kept on each reasoning
        part. `body` is the request's bytes, which made call ids come from.
        """
        self.finished = False
        self._provider = provider
        self._asked = asked
        self._body = body
        self._model: str | None = None
        self._skipped = 0
        self._usage: Usage | None = None
        # The place in the reply of each text, by where the wire has it.
        self._texts: dict[tuple[int, int], int] = {}
        # The place of each reasoning item, by where the wire has it, and the
        # piece of it that came last.
        self._thoughts: dict[int, int] = {}
        self._thought_last: tuple[int, str, int] | None = None
        self._parts = 0
        self._call_ids: set[str] = set()
        self._refused = False

    def feed(self, event: SseEvent) -> list[ModelEvent]:
        """Take one event of the stream and give the model events it completes."""
        if self.finished:
            return []
        try:
            data = parse_object(event.data)
            return self._handle(text_in(data, "type"), data)
        except Unreadable as problem:
            return self._unreadable(str(problem))

    def end_of_stream(self) -> list[ModelEvent]:
        """Say the body is over. A stream that never said it was done has failed."""
        return self._unreadable("the stream ended before it said the reply was done")

    def fail(self, why: Failure) -> list[ModelEvent]:
        """End the reply with a failure, such as a connection that dropped."""
        if self.finished:
            return []
        error = ErrorEvent(
            failure=why, model_reported=self._model, skipped=self._skipped
        )
        return self._last(error)

    def _unreadable(self, why: str) -> list[ModelEvent]:
        return self.fail(failure(self._provider, "transient", {"unreadable": why}))

    def _handle(self, name: str, data: dict[str, Any]) -> list[ModelEvent]:
        match name:
            case "response.created":
                self._read_response(data)
            case "response.output_text.delta":
                return self._text(data)
            case "response.refusal.delta":
                self._refused = True
                return self._text(data)
            case "response.reasoning_summary_text.delta":
                return self._thought(data, "summary_index")
            case "response.reasoning_text.delta":
                return self._thought(data, "content_index")
            case "response.output_item.done":
                return self._item(data, as_object(data.get("item")))
            case "response.completed" | "response.incomplete":
                return self._stop(self._read_response(data))
            case "response.failed":
                error = object_or_empty(self._read_response(data).get("error"))
                return self.fail(failure_in_stream(self._provider, error))
            case "error":
                # The API documents the fields beside `type`. A gateway may
                # put them under `error`, as in a response that is not 200.
                error = object_or_empty(data.get("error")) or data
                return self.fail(failure_in_stream(self._provider, error))
            case _:
                # The API may add events. An unknown one is passed over and counted.
                self._skipped += name not in _PASSED_OVER
        return []

    def _read_response(self, data: dict[str, Any]) -> dict[str, Any]:
        """Take the model's name and the counts from an event that holds them."""
        response = as_object(data.get("response"))
        model = response.get("model")
        if isinstance(model, str):
            self._model = model
        self._usage = _usage(object_or_empty(response.get("usage"))) or self._usage
        return response

    def _text(self, data: dict[str, Any]) -> list[ModelEvent]:
        text = text_in(data, "delta")
        if text == "":
            # A part with no text must not come to exist: it would be sent back.
            return []
        place = (whole_in(data, "output_index"), whole_in(data, "content_index"))
        if place not in self._texts:
            self._texts[place] = self._next_part()
        return [TextEvent(index=self._texts[place], text=text)]

    def _thought(self, data: dict[str, Any], numbered_by: str) -> list[ModelEvent]:
        text = text_in(data, "delta")
        if text == "":
            return []
        item = whole_in(data, "output_index")
        now = (item, numbered_by, whole_in(data, numbered_by))
        last, self._thought_last = self._thought_last, now
        if last is not None and last[0] == item and last != now:
            # Parted as the whole part has them.
            text = f"\n\n{text}"
        if item not in self._thoughts:
            self._thoughts[item] = self._next_part()
        return [ReasoningTextEvent(index=self._thoughts[item], text=text)]

    def _item(self, data: dict[str, Any], item: dict[str, Any]) -> list[ModelEvent]:
        match text_in(item, "type"):
            case "message":
                pass  # Its text came piece by piece.
            case _ if item.get("status") == "incomplete":
                pass  # Cut off by the output limit, so its arguments are not whole.
            case "function_call":
                return [self._call(item)]
            case "reasoning":
                part = reasoning_part(self._provider, self._asked, item)
                shown = self._thoughts.get(data.get("output_index", -1))
                place = self._next_part() if shown is None else shown
                return [ReasoningEvent(index=place, part=part)]
            case _:
                self._skipped += 1
        return []

    def _call(self, item: dict[str, Any]) -> ToolCallEvent:
        place = len(self._call_ids) + 1
        call = call_id(item.get("call_id"), self._call_ids, self._body, place)
        self._call_ids.add(call)
        part = tool_call_part(call, text_in(item, "name"), text_in(item, "arguments"))
        return ToolCallEvent(index=self._next_part(), part=part)

    def _next_part(self) -> int:
        self._parts += 1
        return self._parts - 1

    def _stop(self, response: dict[str, Any]) -> list[ModelEvent]:
        details = object_or_empty(response.get("incomplete_details"))
        why = details.get("reason")
        stop = StopEvent(
            reason=self._reason() if why is None else _INCOMPLETE.get(why, "other"),
            provider_reason=str(why or response.get("status")),
            model_reported=self._model,
            skipped=self._skipped,
        )
        return self._last(stop)

    def _reason(self) -> StopReason:
        if self._refused:
            return "refused"
        return "tool_calls" if self._call_ids else "end"

    def _last(self, event: StopEvent | ErrorEvent) -> list[ModelEvent]:
        self.finished = True
        return [event] if self._usage is None else [UsageEvent(self._usage), event]


def _usage(wire: dict[str, Any]) -> Usage | None:
    """Give the counts, with the cached tokens taken out of the input's total."""
    if not wire:
        return None
    details = object_or_empty(wire.get("input_tokens_details"))
    total = whole_or_none(wire, "input_tokens")
    read = whole_or_none(details, "cached_tokens")
    written = whole_or_none(details, "cache_write_tokens")
    if written is None and read is not None:
        # OpenRouter leaves this out for a model that charges nothing to store,
        # and a missing count would leave the cost of the call unknown.
        written = 0
    return Usage(
        input_uncached=None if total is None else total - (read or 0) - (written or 0),
        cache_read=read,
        cache_write=written,
        output=whole_or_none(wire, "output_tokens"),
        charged_micro_dollars=_charged(wire),
    )


def _charged(wire: dict[str, Any]) -> int | None:
    """Give what OpenRouter says it charged. OpenAI says nothing of it.

    With a key of your own at the company that answered, `cost` is only
    OpenRouter's fee, and what that company charges you stands apart.
    https://openrouter.ai/docs/cookbook/administration/usage-accounting
    """
    amounts = [_dollars(wire.get("cost"))]
    if wire.get("is_byok") is True:
        details = object_or_empty(wire.get("cost_details"))
        amounts.append(_dollars(details.get("upstream_inference_cost")))
    known = [amount for amount in amounts if amount is not None]
    return round(sum(known) * _MICRO) if len(known) == len(amounts) else None


def _dollars(value: object) -> float | None:
    # JSON as Python reads it may hold NaN and Infinity, which are no amount.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if 0 <= value < math.inf else None
