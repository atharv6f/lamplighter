"""Names the span of one model call or one tool call of a run."""

from collections.abc import Sequence

from lamplighter.core.event_types import (
    COMPACTION_REQUEST,
    MODEL_REQUEST,
    TOOL_RESULT,
)
from lamplighter.core.run_spans import SPAN_LAYOUT
from lamplighter.core.vetted_name import reply_tool_calls
from lamplighter.ports import Event, SpanKind, span_id_for


class NoSuchCall:
    """The run made no call at the place asked for."""


NO_SUCH_CALL = NoSuchCall()


def model_call_span(run: Sequence[Event], number: int) -> str | NoSuchCall:
    """Give the span id of the run's model call of that number, from 1.

    `run` is the run's own events in log order. A call that wrote a summary
    is counted too, as `record.sent` counts it.
    """
    asked = [e for e in run if e.type in (MODEL_REQUEST, COMPACTION_REQUEST)]
    if not 1 <= number <= len(asked):
        return NO_SUCH_CALL
    return _span_of(asked[number - 1], "model")


def tool_call_span(
    run: Sequence[Event], reply_seq: int, place: int
) -> str | NoSuchCall | None:
    """Give the span id of a tool call, by its reply's seq and its place there.

    None means the call has no result yet, and so no span. A model can give
    two calls of one reply the same id. Their results are saved in the
    calls' order, so the second call's result is the second with that id.
    """
    reply = next((e for e in run if e.seq == reply_seq), None)
    if reply is None:
        return NO_SUCH_CALL
    # An event that is no reply has no calls.
    ids = [call.get("id") for call in reply_tool_calls(reply)]
    if place >= len(ids):
        return NO_SUCH_CALL
    results = [
        event
        for event in run
        if event.type == TOOL_RESULT
        and event.step == reply.step
        and event.payload.get("call_id") == ids[place]
    ]
    earlier = ids[:place].count(ids[place])
    return _span_of(results[earlier], "tool") if earlier < len(results) else None


def _span_of(event: Event, role: SpanKind) -> str:
    # Every event of a run holds the run's id.
    assert event.run_id is not None
    return span_id_for(SPAN_LAYOUT, event.run_id, role, event.event_id)
