"""Where two runs first differ, model call by model call, from what each saved.

A call is compared by what its request and reply saved: the model asked,
the hash of the text the request was built under, the request's size, and
the tool calls the reply asked for, by name and input. Two calls sent the
same request and answered the same way are equal in all four, so the first
call that differs in any is where the runs part.

The line that says what differs is the harness's own words: it names no
tool, as a tool call's name is written by the model, and no model, as a
model's name is written in your settings.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import (
    COMPACTION,
    COMPACTION_REQUEST,
    MODEL_REQUEST,
    MODEL_RESPONSE,
)
from lamplighter.core.vetted_name import reply_tool_calls
from lamplighter.ports import Event, JsonObject

# The kinds of event that begin a model call: a step's request, and a
# summary's. Each is counted as one call, as `record.sent` counts them.
_ASKED = (MODEL_REQUEST, COMPACTION_REQUEST)
_ANSWERED = (MODEL_RESPONSE, COMPACTION)


@dataclass(frozen=True, slots=True)
class CallSaved:
    """What one model call of a run saved.

    `model` is the provider and the model the provider was asked for, or
    for a request saved before those were, the name of its settings entry.
    `calls` holds each tool call the reply asked for, as its name and its
    input: written as JSON with sorted keys, so the same input compares
    equal, or as the text received when it did not parse. A summary's
    reply, or a reply not saved, asks for none.
    """

    model: str | None
    built_under: str | None
    size_bytes: int | None
    calls: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class CallsDiffer:
    """The first model call at which two runs differ, from 1, and what differs."""

    call: int
    line: str


def calls_saved(events: Sequence[Event], run_id: str) -> tuple[CallSaved, ...]:
    """Give each model call of the run, in the order it was asked."""
    found: list[CallSaved] = []
    asked: JsonObject | None = None
    for event in events:
        if event.run_id != run_id:
            continue
        if event.type in _ASKED:
            if asked is not None:
                found.append(_call(asked, ()))
            asked = event.payload
        elif event.type in _ANSWERED and asked is not None:
            found.append(_call(asked, _calls_of(event)))
            asked = None
    if asked is not None:
        # The run was stopped, or killed, before this call's reply was saved.
        found.append(_call(asked, ()))
    return tuple(found)


def first_difference(
    first: Sequence[CallSaved], second: Sequence[CallSaved]
) -> CallsDiffer | None:
    """Give the first call at which the two runs differ, or None when none does."""
    for index, (one, other) in enumerate(zip(first, second, strict=False)):
        line = _what_differs(one, other)
        if line is not None:
            return CallsDiffer(index + 1, f"At model call {index + 1}, {line}")
    if len(first) == len(second):
        return None
    return CallsDiffer(
        min(len(first), len(second)) + 1,
        f"The first run made {_calls(len(first))} and the second"
        f" {_calls(len(second))}.",
    )


def _what_differs(one: CallSaved, other: CallSaved) -> str | None:
    # In the order a request is made: the model first, then what it was
    # built under, then its size, then what came back.
    if one.model != other.model:
        return "the runs asked different models."
    if one.built_under != other.built_under:
        return (
            "the requests were built under different texts: the system texts"
            " or the tools changed."
        )
    if one.size_bytes != other.size_bytes:
        return (
            f"the requests differ in size: {one.size_bytes} bytes against"
            f" {other.size_bytes}."
        )
    if len(one.calls) != len(other.calls):
        return (
            f"the first reply asked for {_tools(one)} and the second for"
            f" {_tools(other)}."
        )
    if one.calls != other.calls:
        return "the replies asked for different tool calls, or other input."
    return None


def _call(asked: JsonObject, calls: tuple[tuple[str, str], ...]) -> CallSaved:
    provider, called = asked.get("provider"), asked.get("model")
    model = (
        f"{provider}/{called}"
        if isinstance(provider, str) and isinstance(called, str)
        else asked.get("model_name")
    )
    under = asked.get("built_under")
    size = asked.get("size_bytes")
    return CallSaved(
        model=model if isinstance(model, str) else None,
        built_under=under if isinstance(under, str) else None,
        size_bytes=size if isinstance(size, int) else None,
        calls=calls,
    )


def _calls_of(reply: Event) -> tuple[tuple[str, str], ...]:
    return tuple(call_key(call) for call in reply_tool_calls(reply))


def call_key(call: JsonObject) -> tuple[str, str]:
    """Give a saved tool call's name and input, to compare calls by what they ask."""
    name = call.get("name")
    return (name if isinstance(name, str) else "", _input(call))


def _input(call: JsonObject) -> str:
    # Input that did not parse is kept as received, so two broken inputs
    # are still told apart.
    given = call.get("arguments")
    if given is None:
        raw = call.get("raw_arguments")
        return f"unparsed:{raw}" if isinstance(raw, str) else "unparsed:"
    return json.dumps(given, sort_keys=True, ensure_ascii=False)


def _tools(call: CallSaved) -> str:
    count = len(call.calls)
    return "1 tool call" if count == 1 else f"{count} tool calls"


def _calls(count: int) -> str:
    return "1 model call" if count == 1 else f"{count} model calls"
