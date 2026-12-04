"""A session's tainting tool results, each with the call it answers. Pure."""

from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

from lamplighter.core.event_types import MODEL_RESPONSE, TOOL_RESULT
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import is_whole, tool_calls
from lamplighter.core.screen_pending import UNKNOWN_TOOL
from lamplighter.core.screen_text import screened_text
from lamplighter.core.taint import holds_outside_text
from lamplighter.ports import Event, JsonObject, ToolCallPart, from_stored


@dataclass(frozen=True, slots=True)
class TaintedResult:
    """One tainting tool result, by the words the screen reads.

    `run_id` is the run it was saved in, and `tool` the name of the call
    it answers, or `unknown`. `file_name` is the path a `read_file` call
    named, and `host` the host of a call's `url`, each None when the call
    named none.
    """

    seq: int
    at: str
    run_id: str | None
    tool: str
    outside: bool
    text: str
    file_name: str | None
    host: str | None


def tainted_results(events: Sequence[Event]) -> tuple[TaintedResult, ...]:
    """Give every tainting tool result of a session, oldest first.

    Each result answers the first open call with its id in the reply
    before it, as the request's builder pairs them, since two calls may
    share an id. A result whose call no reply names is still given, under
    the tool name `unknown`.

    Raises ValueError for a payload that does not fit its type.
    """
    open_calls: list[ToolCallPart] = []
    found: list[TaintedResult] = []
    for event in events:
        if event.type == MODEL_RESPONSE:
            reply = from_stored(Reply, event.payload)
            open_calls = list(tool_calls(reply)) if is_whole(reply) else []
        elif event.type == TOOL_RESULT:
            call = _answered(open_calls, event.payload.get("call_id"))
            if holds_outside_text(event):
                found.append(_result(event, call))
    return tuple(found)


def _answered(open_calls: list[ToolCallPart], call_id: object) -> ToolCallPart | None:
    # The call is taken off the open list, so the next result with the
    # same id answers the next call.
    for place, call in enumerate(open_calls):
        if call.id == call_id:
            return open_calls.pop(place)
    return None


def _result(event: Event, call: ToolCallPart | None) -> TaintedResult:
    text = event.payload.get("text")
    if not isinstance(text, str):
        raise ValueError("a tool result holds its text")
    outside = event.payload.get("outside") is True
    arguments: JsonObject = {}
    if call is not None and call.arguments is not None:
        arguments = call.arguments
    path = arguments.get("path")
    read_path = None
    if call is not None and call.name == "read_file" and isinstance(path, str):
        read_path = path
    return TaintedResult(
        seq=event.seq,
        at=event.at,
        run_id=event.run_id,
        tool=UNKNOWN_TOOL if call is None else call.name,
        outside=outside,
        text=screened_text(text, outside),
        file_name=read_path,
        host=_host(arguments.get("url")),
    )


def _host(url: object) -> str | None:
    # A url that does not parse names no host, as one with none does.
    if not isinstance(url, str):
        return None
    try:
        return urlsplit(url).hostname
    except ValueError:
        return None
