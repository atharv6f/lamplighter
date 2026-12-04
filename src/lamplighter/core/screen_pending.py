"""Which tool results of a session the screen has yet to read. Pure."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import (
    MODEL_REQUEST,
    MODEL_RESPONSE,
    SCREEN_RESULT,
    TOOL_RESULT,
)
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import is_whole, tool_calls
from lamplighter.core.taint import holds_outside_text
from lamplighter.ports import Event, from_stored

UNKNOWN_TOOL = "unknown"


@dataclass(frozen=True, slots=True)
class UnscreenedResult:
    """One tainting tool result no model has seen and the screen has not read.

    `seq` is the result's own place, `tool` the name of the call it answers,
    `text` its text as saved, and `outside` says it is wrapped as
    `outside_text`.
    """

    seq: int
    call_id: str
    tool: str
    text: str
    outside: bool


def unscreened_results(events: Sequence[Event]) -> tuple[UnscreenedResult, ...]:
    """Give the session's tainting results that no model has seen and no screen read.

    A result after the newest `model_request` is one no model has seen yet,
    so a result saved before the screen was turned on is never screened.
    Taint is read from the flag saved on the result, not from the tools a
    run lists now, so a result of a tool no longer listed is still read. A
    screen result names its result by seq, since two calls may share an id.
    The tool's name is only reported, so a result whose call the newest
    reply does not name is still screened, under the name `unknown`.

    Raises ValueError for a payload that does not fit its type.
    """
    newest_request = max(
        (event.seq for event in events if event.type == MODEL_REQUEST), default=0
    )
    screened = {
        _whole(event, "result_seq") for event in events if event.type == SCREEN_RESULT
    }
    waiting = [
        event
        for event in events
        if event.type == TOOL_RESULT
        and holds_outside_text(event)
        and event.seq > newest_request
        and event.seq not in screened
    ]
    if not waiting:
        return ()
    names = _call_names(events)
    return tuple(
        _unscreened(event, names.get(event.seq, UNKNOWN_TOOL)) for event in waiting
    )


def _call_names(events: Sequence[Event]) -> dict[int, str]:
    # Each result after the newest reply answers one of its calls. Two
    # calls may share an id, and a result answers the first open one with
    # its id, as the request's builder pairs them.
    reply = next((e for e in reversed(events) if e.type == MODEL_RESPONSE), None)
    if reply is None:
        return {}
    stored = from_stored(Reply, reply.payload)
    if not is_whole(stored):
        return {}
    open_calls = [(call.id, call.name) for call in tool_calls(stored)]
    names: dict[int, str] = {}
    for event in events:
        if event.type != TOOL_RESULT or event.seq < reply.seq:
            continue
        call_id = event.payload.get("call_id")
        found = next((n for n, (i, _) in enumerate(open_calls) if i == call_id), None)
        if found is not None:
            names[event.seq] = open_calls.pop(found)[1]
    return names


def _unscreened(event: Event, tool: str) -> UnscreenedResult:
    call_id = event.payload.get("call_id")
    text = event.payload.get("text")
    if not isinstance(call_id, str) or not isinstance(text, str):
        raise ValueError("a tool result holds its call id and its text")
    return UnscreenedResult(
        seq=event.seq,
        call_id=call_id,
        tool=tool,
        text=text,
        outside=event.payload.get("outside") is True,
    )


def _whole(event: Event, name: str) -> int:
    value = event.payload.get(name)
    if type(value) is not int:
        raise ValueError(f"{event.type} holds a whole number under {name}")
    return value
