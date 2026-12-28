"""`record.trace`: the address of a run's trace in the trace viewer on this Mac.

The app opens the address; it draws no trace itself. The viewer finds a
trace, or one span of it, by the id it was sent under, through its own
redirects `/redirects/traces/<id>` and `/redirects/spans/<id>`, so no id of
the viewer's own is needed.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.adapters import local_address
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.wire_developer import DeveloperParts
from lamplighter.core import (
    NO_SUCH_CALL,
    NoSuchCall,
    model_call_span,
    spans_of_run,
    tool_call_span,
)
from lamplighter.core.link import marked, step_place
from lamplighter.ports import Event, Failure, TraceViewer
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

NO_RUN = "No run has that id."
NO_CALL = "This run made no such call."
ONE_CALL = "Give `step` or `item`, not both."
# The app shows these as they are, under the button that was pressed. The
# reason behind a failure goes to the log.
TRACES_OFF = "Tracing is off"
NOT_SENT = "This isn't in Phoenix yet"
GONE = "This was deleted from Phoenix"
VIEWER_DOWN = "Phoenix isn't running"
VIEWER_SLOW = "Phoenix isn't responding"
NOT_CHECKED = "Couldn't check whether this is in Phoenix"

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _Page:
    """A page of the viewer, and the span it must hold to show it."""

    path: str
    span_id: str


async def record_trace(
    context: LinkContext, params: records.RecordTraceParams
) -> records.RecordTraceReturns | Refusal | Failure:
    """Give the address on 127.0.0.1 of the run's trace, or why there is none now.

    With `step` or `item` it is the page of that one model call or tool
    call. There is none while traces are off, before what is asked for was
    sent, once it was deleted in the viewer, and while the viewer does not
    answer. A run's spans are sent as its events are, so a run still
    working has a trace that grows.
    """
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    run = await _run_events(context, params.run)
    if isinstance(run, Failure | Refusal):
        return run
    if params.step is not None and params.item is not None:
        return refusal("bad_request", ONE_CALL)
    traces = context.own.get(DeveloperParts).traces
    viewer = None if traces is None else local_address(traces.address())
    if traces is None or traces.parts.viewer is None or viewer is None:
        return _none(TRACES_OFF, head)
    mark = await traces.parts.cursor.read()
    # The cursor is a file of its own beside the store. One that cannot be
    # read leaves only this page without a trace, so it is said here.
    if isinstance(mark, Failure):
        _log.warning("How far spans were sent could not be read: %s", mark.message)
        return _none(NOT_CHECKED, head)
    page = _page_of(run, mark.pos, params)
    if isinstance(page, NoSuchCall):
        return refusal("no_such", NO_CALL)
    if page is None:
        return _none(NOT_SENT, head)
    why = await _why_not(traces.parts.viewer(viewer), page.span_id)
    if why is not None:
        return _none(why, head)
    return records.RecordTraceReturns(
        address=f"{viewer}/redirects/{page.path}", why_not=None, at_pos=head
    )


async def _run_events(
    context: LinkContext, run_id: str
) -> list[Event] | Refusal | Failure:
    session_id = await context.log.session_of_run(run_id)
    if isinstance(session_id, Failure):
        return session_id
    if session_id is None:
        return refusal("no_such", NO_RUN)
    events = await context.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    run = [event for event in events if event.run_id == run_id]
    # A session deleted after the log named it has none.
    return run or refusal("no_such", NO_RUN)


def _page_of(
    run: Sequence[Event], sent_to: int, params: records.RecordTraceParams
) -> _Page | NoSuchCall | None:
    """Give the page asked for, or None while its span is not sent yet."""
    sent = [
        made.span
        for made in spans_of_run([event for event in run if event.pos <= sent_to])
    ]
    if params.step is None and params.item is None:
        # Any span will do to ask whether the viewer holds the trace.
        return _Page(f"traces/{sent[-1].trace_id}", sent[-1].span_id) if sent else None
    span_id = _call_asked_for(run, params)
    if isinstance(span_id, NoSuchCall):
        return span_id
    if span_id not in {span.span_id for span in sent}:
        return None
    return _Page(f"spans/{span_id}", span_id)


def _call_asked_for(
    run: Sequence[Event], params: records.RecordTraceParams
) -> str | NoSuchCall | None:
    if params.step is not None:
        return model_call_span(run, params.step)
    place = step_place(params.item or "")
    if place is None or place.session_id != run[0].session_id:
        return NO_SUCH_CALL
    return tool_call_span(run, place.reply_seq, place.call_index)


async def _why_not(viewer: TraceViewer, span_id: str) -> str | None:
    held = await viewer.holds(span_id)
    if isinstance(held, Failure):
        _log.warning(
            "The trace viewer did not say if it holds a span: %s", held.message
        )
        said = {"unavailable": VIEWER_DOWN, "timeout": VIEWER_SLOW}
        return said.get(held.kind, NOT_CHECKED)
    return None if held else GONE


def _none(why: str, head: int) -> records.RecordTraceReturns:
    return records.RecordTraceReturns(
        address=None, why_not=marked(why, "harness"), at_pos=head
    )
