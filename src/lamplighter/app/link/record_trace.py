"""`record.trace` and `session.trace`: a run's page and a chat's in the trace viewer.

The app opens the address; it draws no trace itself. The viewer finds a
trace, or one span of it, by the id it was sent under, through its own
redirects `/redirects/traces/<id>` and `/redirects/spans/<id>`, so no id of
the viewer's own is needed. It has no such redirect to the page of a whole
chat that takes our id, so the viewer is asked for that page's path.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.adapters import local_address
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.session_now import session_now
from lamplighter.app.link.wire_developer import DeveloperParts
from lamplighter.core import (
    NO_SUCH_CALL,
    NoSuchCall,
    model_call_span,
    runs_of_chat,
    spans_of_run,
    tool_call_span,
)
from lamplighter.core.link import marked, step_place
from lamplighter.ports import Event, Failure, TraceViewer
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

NO_RUN = "No run has that id."
NO_SESSION = "No session has that id."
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


@dataclass(frozen=True, slots=True)
class _View:
    """The viewer at the address in force, and the log position spans were sent to."""

    address: str
    viewer: TraceViewer
    sent_to: int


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
    view = await _view(context)
    if isinstance(view, str):
        return _none(view, head)
    page = _page_of(run, view.sent_to, params)
    if isinstance(page, NoSuchCall):
        return refusal("no_such", NO_CALL)
    if page is None:
        return _none(NOT_SENT, head)
    held = await view.viewer.holds(page.span_id)
    if isinstance(held, Failure) or not held:
        return _none(_why_not(held if isinstance(held, Failure) else None), head)
    return records.RecordTraceReturns(
        address=f"{view.address}/redirects/{page.path}", why_not=None, at_pos=head
    )


async def session_trace(
    context: LinkContext, params: records.SessionTraceParams
) -> records.SessionTraceReturns | Refusal | Failure:
    """Give the address on 127.0.0.1 of the page of a whole chat, or why there is none.

    The page is the one that holds the newest span sent of the chat, so it
    is right while a move or a new name is still on its way to the viewer.
    """
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await session_now(context, params.session, head)
    if isinstance(found, Failure):
        return found
    if found is None:
        return refusal("no_such", NO_SESSION)
    runs = await runs_of_chat(context.log, params.session)
    if isinstance(runs, Failure):
        return runs
    view = await _view(context)
    if isinstance(view, str):
        return _no_chat(view, head)
    sent = [
        made for run in runs for made in spans_of_run(run) if made.pos <= view.sent_to
    ]
    if not sent:
        return _no_chat(NOT_SENT, head)
    newest = max(sent, key=lambda made: made.pos).span
    path = await view.viewer.chat_page(newest.span_id)
    if not isinstance(path, str):
        return _no_chat(_why_not(path), head)
    return records.SessionTraceReturns(
        address=f"{view.address}{path}", why_not=None, at_pos=head
    )


async def _view(context: LinkContext) -> _View | str:
    """Give the viewer spans go to and how far they were sent, or why there is none."""
    traces = context.own.get(DeveloperParts).traces
    address = None if traces is None else local_address(traces.address())
    if traces is None or traces.parts.viewer is None or address is None:
        return TRACES_OFF
    mark = await traces.parts.cursor.read()
    # The cursor is a file of its own beside the store. One that cannot be
    # read leaves only this page without a trace, so it is said here.
    if isinstance(mark, Failure):
        _log.warning("How far spans were sent could not be read: %s", mark.message)
        return NOT_CHECKED
    return _View(address, traces.parts.viewer(address), mark.pos)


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


def _why_not(answer: Failure | None) -> str:
    """Say why the viewer shows no page: it failed to say, or holds no such span."""
    if answer is None:
        return GONE
    _log.warning("The trace viewer did not say if it holds a span: %s", answer.message)
    said = {"unavailable": VIEWER_DOWN, "timeout": VIEWER_SLOW}
    return said.get(answer.kind, NOT_CHECKED)


def _none(why: str, head: int) -> records.RecordTraceReturns:
    return records.RecordTraceReturns(
        address=None, why_not=marked(why, "harness"), at_pos=head
    )


def _no_chat(why: str, head: int) -> records.SessionTraceReturns:
    return records.SessionTraceReturns(
        address=None, why_not=marked(why, "harness"), at_pos=head
    )
