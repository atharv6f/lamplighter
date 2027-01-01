"""Turns the events of one chat completions stream into model events."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal, cast

from lamplighter.adapters.openai_chat.errors import failure, failure_for_error
from lamplighter.adapters.openai_chat.parts import (
    ADAPTER,
    THINKING,
    reasoning_part,
    signature_part,
    summary_part,
)
from lamplighter.adapters.openai_chat.repeats import RepeatWatch
from lamplighter.adapters.openai_chat.swallowed import (
    as_it_ended,
    give_back_swallowed,
    runs_into_a_call,
)
from lamplighter.adapters.openai_chat.thought_tags import ThoughtTags, Told
from lamplighter.adapters.sse import SseEvent
from lamplighter.adapters.wire_calls import call_id, tool_call_part, wrote_markup
from lamplighter.adapters.wire_json import (
    Unreadable,
    as_object,
    list_or_empty,
    object_or_empty,
    parse_object,
    whole_or_none,
)
from lamplighter.ports import (
    ErrorEvent,
    Failure,
    FailureKind,
    JsonValue,
    ModelEvent,
    ModelRequest,
    ReasoningEvent,
    ReasoningTextEvent,
    StopEvent,
    StopReason,
    TextEvent,
    ToolCallEvent,
    ToolCallPart,
    Usage,
    UsageEvent,
)

_REASONS: dict[str, StopReason] = {
    "stop": "end",
    "tool_calls": "tool_calls",
    "length": "max_output",
    "content_filter": "refused",
}
# llama.cpp names the field one way, MLX and vLLM the other. Both are read
# before `content` and `content` before `tool_calls`, the order the servers
# write them in one chunk.
_REASONING_FIELDS = ("reasoning_content", "reasoning")
# A stream error comes with no status of its own.
_STREAM_ERROR_STATUS = 500

# What a piece of a tool call is refused for, in the words of the failure.
_NO_INDEX = "a tool call piece had no index"
_SPLIT_CALL = "a tool call came in pieces split by another part"
# Why a call's arguments could not be read. The model is told so.
_TWO_VALUES = "an argument was written twice, with two values"
_RAN_ON = "a text in it was not ended before the next call began"
_NO_END = (
    "the same text came in it again and again, so it was stopped before its end and did"
    " nothing. Write that text once, or in several calls if it belongs there many times"
)

# Thinking takes room from the call after it. How much is told only at a reply's end, so
# it is taken to be as little as its length allows, and a call is never stopped early.
_MOST_CHARS_PER_TOKEN = 4

_MARKUP: dict[str, JsonValue] = {"model_output": "call_markup"}

type _Kind = Literal["text", "reasoning", "tool_call"]


@dataclass(frozen=True, slots=True)
class Reading:
    """How the replies of one server are read, where servers differ.

    `made_by` is the adapter's name, for reasoning parts, and `model` the
    model asked for. `failure` builds a failure of the adapter, and
    `failure_for_error` the one for an error inside a stream. `usage` reads
    the token counts. `tags_thoughts` says that its thinking stands in the
    text, between tags. `stops_repeats` says that a call that only repeats itself is
    ended here. A server that counts for money tells its counts last, so a reply
    ended before that would have no known cost. One ended here has no counts either, as
    one that is cancelled has none, so a run's token limit doesn't see it.
    """

    made_by: str
    model: str
    failure: Callable[[FailureKind, dict[str, JsonValue]], Failure]
    failure_for_error: Callable[[object], Failure]
    usage: Callable[[dict[str, Any]], Usage]
    tags_thoughts: bool = False
    stops_repeats: bool = False


def local_reading(model: str) -> Reading:
    """Give how the replies of a server on this Mac are read."""
    return Reading(
        made_by=ADAPTER,
        model=model,
        failure=failure,
        failure_for_error=lambda error: failure_for_error(_STREAM_ERROR_STATUS, error),
        usage=_usage,
        stops_repeats=True,
    )


@dataclass(slots=True)
class _Open:
    """The one part the stream is adding to: text, reasoning or one tool call.

    `wire_index` is the call's `index` on the wire, or None where it has
    none. `extra` is what the server signed the call with.
    """

    kind: _Kind
    index: int
    watch: RepeatWatch
    wire_index: int | None = None
    text: str = ""
    call_id: object = None
    name: str = ""
    extra: dict[str, Any] = field(default_factory=dict[str, Any])
    field: str = ""

    def goes_on(self, wire_index: int | None, call_id: object) -> bool:
        """Say whether a piece with this index and id adds to this call."""
        return (
            self.kind == "tool_call"
            and wire_index in (None, self.wire_index)
            and (not call_id or not self.call_id or call_id == self.call_id)
        )


@dataclass(slots=True)
class _Reply:
    """What the reply has given so far, for the checks at its end."""

    text: str = ""
    calls: int = 0
    # The index and the id of each finished call, as the wire had them.
    closed: list[tuple[int | None, object]] = field(
        default_factory=list[tuple[int | None, object]]
    )
    ids: set[str] = field(default_factory=set[str])


class ReplyAssembler:
    """Takes the events of one stream in order and gives the model events they make."""

    def __init__(
        self,
        reading: Reading,
        body: bytes,
        request: ModelRequest,
        call_markers: Sequence[str],
    ) -> None:
        """Start with nothing received.

        `reading` says how this server's replies are read. `request` is what was
        asked, and `body` its bytes, for made ids. `call_markers` are texts only a
        call in the model's own markup holds. A reply that writes a call in that
        markup ends as a failure: anywhere in its text when tools were offered, and
        from the start of a line when none were.
        """
        self.finished = False
        self._reading = reading
        self._body = body
        self._schemas = {tool.name: tool.arguments_schema for tool in request.tools}
        self._markers = tuple(call_markers)
        self._model: str | None = None
        self._open: _Open | None = None
        self._parts = 0
        self._tags = ThoughtTags() if reading.tags_thoughts else None
        self._reply = _Reply()
        self._reason: str | None = None
        self._usage: Usage | None = None
        self._max_output = request.max_output
        # How many characters the thinking and the calls that are closed came to.
        self._written = 0

    def feed(self, event: SseEvent) -> list[ModelEvent]:
        """Take one event of the stream and give the model events it completes."""
        if self.finished:
            return []
        if event.data == "[DONE]":
            return self._end()
        try:
            return self._handle(parse_object(event.data))
        except Unreadable as problem:
            return self._failed("transient", {"unreadable": str(problem)})
        except _StreamFault as fault:
            return self._failed("transient", {"stream_fault": str(fault)})

    def end_of_stream(self) -> list[ModelEvent]:
        """Say the body is over. One that never sent [DONE] has failed."""
        detail = "the stream ended before it said the reply was complete"
        return self._failed("transient", {"unreadable": detail})

    def fail(self, why: Failure) -> list[ModelEvent]:
        """End the reply with a failure. Counts already received still come first."""
        if self.finished:
            return []
        self.finished = True
        usage = [UsageEvent(self._usage)] if self._usage else []
        return [*usage, ErrorEvent(failure=why, model_reported=self._model, skipped=0)]

    def _failed(
        self, kind: FailureKind, detail: dict[str, JsonValue]
    ) -> list[ModelEvent]:
        return self.fail(self._reading.failure(kind, detail))

    def _handle(self, data: dict[str, Any]) -> list[ModelEvent]:
        if "error" in data:
            return self.fail(self._reading.failure_for_error(data["error"]))
        model = data.get("model")
        if isinstance(model, str):
            self._model = model
        usage = data.get("usage")
        if usage is not None:
            self._usage = self._reading.usage(as_object(usage))
        choices = list_or_empty(data.get("choices"))
        if not choices:
            return []
        # Only the first choice is read. This adapter never asks for more.
        choice = as_object(choices[0])
        events = self._delta(object_or_empty(choice.get("delta")))
        reason = choice.get("finish_reason")
        if isinstance(reason, str):
            self._reason = reason
            events += [*self._kept_back(), *self._close()]
        return events

    def _delta(self, delta: dict[str, Any]) -> list[ModelEvent]:
        events: list[ModelEvent] = []
        for name in _REASONING_FIELDS:
            events += self._thought(name, delta.get(name))
        content = delta.get("content")
        if isinstance(content, list):
            # Mistral's way, for a model that thinks.
            for item in list_or_empty(cast(object, content)):
                piece = as_object(item)
                for thought in list_or_empty(piece.get("thinking")):
                    events += self._thought(THINKING, as_object(thought).get("text"))
                events += self._said(piece.get("text"))
        else:
            events += self._content(content)
        calls = list_or_empty(delta.get("tool_calls"))
        if calls:
            events += self._kept_back()
        for call in calls:
            if not self.finished:
                events += self._call_piece(as_object(call))
        return events

    def _content(self, text: object) -> list[ModelEvent]:
        if self._tags is None or not isinstance(text, str):
            return self._said(text)
        return self._told(self._tags.split(text))

    def _kept_back(self) -> list[ModelEvent]:
        """Give the end of a tagged text, once something else follows it."""
        return [] if self._tags is None else self._told(self._tags.rest())

    def _told(self, pieces: Sequence[Told]) -> list[ModelEvent]:
        events: list[ModelEvent] = []
        for kind, piece in pieces:
            if kind == "text":
                events += self._said(piece)
            else:
                events += self._thought("", piece)
        return events

    def _thought(self, field: str, text: object) -> list[ModelEvent]:
        if not isinstance(text, str) or not text:
            return []
        opened, events = self._into("reasoning")
        opened.text += text
        opened.field = field
        return [*events, ReasoningTextEvent(index=opened.index, text=text)]

    def _said(self, text: object) -> list[ModelEvent]:
        if not isinstance(text, str) or not text:
            return []
        opened, events = self._into("text")
        self._reply.text += text
        return [*events, TextEvent(index=opened.index, text=text)]

    def _call_piece(self, call: dict[str, Any]) -> list[ModelEvent]:
        opened, events = self._into_call(whole_or_none(call, "index"), call.get("id"))
        # The id and the name are set, never joined: some servers send them
        # again on every piece.
        if call.get("id"):
            opened.call_id = call["id"]
        opened.extra |= object_or_empty(call.get("extra_content"))
        function = object_or_empty(call.get("function"))
        name = function.get("name")
        if isinstance(name, str) and name:
            opened.name = name
        arguments = function.get("arguments")
        if isinstance(arguments, str):
            opened.text += arguments
            if self._reading.stops_repeats and opened.watch.sees_no_end(opened.text):
                return [*events, *self._stopped_in(opened)]
        return events

    def _stopped_in(self, opened: _Open) -> list[ModelEvent]:
        """End the reply in a call that has no end. The model is told why."""
        if self._wrote_markup():
            return self._failed("transient", _MARKUP)
        self._open = None
        self.finished = True
        made = call_id(
            opened.call_id, self._reply.ids, self._body, self._reply.calls + 1
        )
        part = ToolCallPart(made, opened.name, None, opened.text, _NO_END)
        usage = [UsageEvent(self._usage)] if self._usage else []
        stop = StopEvent("tool_calls", "repeated itself", self._model, skipped=0)
        return [ToolCallEvent(opened.index, part), *usage, stop]

    def _into_call(
        self, wire_index: int | None, call_id: object
    ) -> tuple[_Open, list[ModelEvent]]:
        """Give the open call this piece adds to, or a new one.

        An id of its own starts a new call, whatever the index: a server may
        send whole calls that all have the index 0, or none.
        """
        if self._open and self._open.goes_on(wire_index, call_id):
            return self._open, []
        if not call_id and wire_index is None:
            raise _StreamFault(_NO_INDEX)
        for index, closed_id in self._reply.closed:
            if call_id == closed_id if call_id else index == wire_index:
                raise _StreamFault(_SPLIT_CALL)
        return self._start("tool_call", wire_index)

    def _into(self, kind: _Kind) -> tuple[_Open, list[ModelEvent]]:
        """Give the open part of this kind, closing the one before if it differs."""
        if self._open and self._open.kind == kind:
            return self._open, []
        return self._start(kind, None)

    def _start(
        self, kind: _Kind, wire_index: int | None
    ) -> tuple[_Open, list[ModelEvent]]:
        if self._open:
            self._written += len(self._open.text)
        events = self._close()
        written = self._written + len(self._reply.text)
        room = self._max_output - written // _MOST_CHARS_PER_TOKEN
        # The index is given when the part opens, so indexes come in order
        # with no gaps whatever closes when.
        self._open = _Open(kind, self._parts, RepeatWatch(room), wire_index)
        self._parts += 1
        return self._open, events

    def _close(self) -> list[ModelEvent]:
        opened, self._open = self._open, None
        if opened is None or opened.kind == "text":
            # A text part's pieces went out as they came.
            return []
        if opened.kind == "reasoning":
            made_by = self._reading.made_by
            # No field means that it stood in the text, between tags.
            part = (
                reasoning_part(made_by, opened.text, opened.field)
                if opened.field
                else summary_part(made_by, opened.text)
            )
            return [ReasoningEvent(index=opened.index, part=part)]
        reply = self._reply
        reply.calls += 1
        reply.closed.append((opened.wire_index, opened.call_id))
        made = call_id(opened.call_id, reply.ids, self._body, reply.calls)
        reply.ids.add(made)
        part = self._mended(tool_call_part(made, opened.name, opened.text), opened.text)
        return [
            ToolCallEvent(index=opened.index, part=part),
            *self._signed(made, opened),
        ]

    def _mended(self, call: ToolCallPart, text: str) -> ToolCallPart:
        schema = self._schemas.get(call.name)
        if schema is None or call.arguments is None:
            return call
        came = as_it_ended(call.name, text) or call.arguments
        arguments = give_back_swallowed(came, schema)
        if arguments is None:
            return ToolCallPart(call.id, call.name, None, text, _TWO_VALUES)
        if runs_into_a_call(arguments, self._schemas):
            return ToolCallPart(call.id, call.name, None, text, _RAN_ON)
        return replace(call, arguments=arguments)

    def _signed(self, made: str, opened: _Open) -> list[ModelEvent]:
        """Give a part of its own for what the server signed a call with."""
        if not opened.extra:
            return []
        reading = self._reading
        part = signature_part(reading.made_by, reading.model, made, opened.extra)
        self._parts += 1
        return [ReasoningEvent(index=self._parts - 1, part=part)]

    def _wrote_markup(self) -> bool:
        return wrote_markup(self._reply.text, self._markers, bool(self._schemas))

    def _end(self) -> list[ModelEvent]:
        closed = self._close()
        if self._wrote_markup():
            return self._failed("transient", _MARKUP)
        if self._reason == "tool_calls" and self._reply.calls == 0:
            # MLX drops a call it cannot parse and still says it made calls.
            return self._failed("transient", {"model_output": "dropped_calls"})
        self.finished = True
        reason = self._reason or ""
        usage = [UsageEvent(self._usage)] if self._usage else []
        stop = StopEvent(
            reason=_REASONS.get(reason, "other"),
            provider_reason=reason,
            model_reported=self._model,
            skipped=0,
        )
        return [*closed, *usage, stop]


class _StreamFault(Exception):
    """Pieces of a reply that cannot be put together. Caught in `feed`."""


def _usage(usage: dict[str, Any]) -> Usage:
    prompt = whole_or_none(usage, "prompt_tokens")
    details = object_or_empty(usage.get("prompt_tokens_details"))
    read = whole_or_none(details, "cached_tokens")
    output = whole_or_none(usage, "completion_tokens")
    if prompt is None or read is None:
        # The split is not known, so no part of it is given.
        return Usage(None, None, None, output)
    # vLLM counts what it wrote to its cache. llama.cpp reads every prompt
    # token from its cache or not, and has no write count.
    write = whole_or_none(details, "created_cache_tokens") or 0
    return Usage(prompt - read - write, read, write, output)
