"""`record.trace`: the address of one run's trace in the trace viewer on this Mac.

The app opens the address; it draws no trace itself. The viewer finds a
trace by the id its spans were sent under, through its own redirect
`/redirects/traces/<id>`, so no id of the viewer's own is needed.
"""

from lamplighter.adapters import local_address
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.wire_developer import DeveloperParts, TraceView
from lamplighter.core import SPAN_LAYOUT
from lamplighter.core.link import marked
from lamplighter.ports import RUN_STARTED, Failure, trace_id_for
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

NO_RUN = "No run has that id."
TRACES_OFF = "Traces are off: the trace store's address is not on this Mac."
NOT_SENT = "This run's spans are not sent to the trace viewer yet."
VIEWER_DOWN = "The trace viewer is not answering: {why}"
CURSOR_UNREAD = "How far spans were sent could not be read: {why}"


async def record_trace(
    context: LinkContext, params: records.RecordTraceParams
) -> records.RecordTraceReturns | Refusal | Failure:
    """Give the run's trace address on 127.0.0.1, or why there is none now.

    There is none while traces are off, before the exporter has sent the
    run's first span, and while the viewer does not answer. A run's spans
    are sent as its events are, so a run still working has a trace that
    grows.
    """
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    session_id = await context.log.session_of_run(params.run)
    if isinstance(session_id, Failure):
        return session_id
    if session_id is None:
        return refusal("no_such", NO_RUN)
    traces = context.own.get(DeveloperParts).traces
    viewer = None if traces is None else local_address(traces.address())
    if traces is None or viewer is None:
        return _none(TRACES_OFF, head)
    begun = await _begun_at(context, session_id, params.run)
    if isinstance(begun, Failure):
        return begun
    if begun is None:
        return refusal("no_such", NO_RUN)
    why = await _why_not(traces, viewer, begun)
    if why is not None:
        return _none(why, head)
    trace_id = trace_id_for(SPAN_LAYOUT, session_id, params.run)
    return records.RecordTraceReturns(
        address=f"{viewer}/redirects/traces/{trace_id}", why_not=None, at_pos=head
    )


async def _begun_at(
    context: LinkContext, session_id: str, run_id: str
) -> int | None | Failure:
    # The place of the run's `run_started`, or None once its session is
    # deleted after the log named it.
    events = await context.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    return next(
        (
            event.pos
            for event in events
            if event.type == RUN_STARTED and event.run_id == run_id
        ),
        None,
    )


async def _why_not(traces: TraceView, viewer: str, begun: int) -> str | None:
    mark = await traces.parts.cursor.read()
    # The cursor is a file of its own beside the store. One that cannot be
    # read leaves only this page without a trace, so it is said here.
    if isinstance(mark, Failure):
        return CURSOR_UNREAD.format(why=mark.message)
    if mark.pos < begun:
        return NOT_SENT
    if traces.parts.health is None:
        return TRACES_OFF
    down = await traces.parts.health(viewer).health()
    return None if down is None else VIEWER_DOWN.format(why=down.message)


def _none(why: str, head: int) -> records.RecordTraceReturns:
    return records.RecordTraceReturns(
        address=None, why_not=marked(why, "harness"), at_pos=head
    )
