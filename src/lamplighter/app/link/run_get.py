"""`run.get`: one run, as its session's events leave it now."""

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import session_events
from lamplighter.core.link import timeline_of
from lamplighter.ports import Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

_NO_RUN = "No run has that id."


async def run_get(
    context: LinkContext, params: records.RunGetParams
) -> records.RunGetReturns | Refusal | Failure:
    """Give one run by its id, folded from its session's events as the stream folds.

    A run's id says nothing of its session, so the log is asked which
    session it started in. A run saved after the place the answer is read
    at is not there yet, and is `no_such` as a run never saved is.
    """
    # Taken first, so a change saved after it comes on the stream.
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    session_id = await context.log.session_of_run(params.run)
    if isinstance(session_id, Failure):
        return session_id
    if session_id is None:
        return refusal("no_such", _NO_RUN)
    parts = context.feed.parts
    read = await session_events(parts.log, parts.outside, session_id, head + 1)
    if isinstance(read, Failure):
        return read
    run = timeline_of(*read).runs.get(params.run)
    if run is None:
        return refusal("no_such", _NO_RUN)
    return records.RunGetReturns(run=run, at_pos=head)
