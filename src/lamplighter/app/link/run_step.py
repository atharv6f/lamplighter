"""`run.step`: one step in full, read from its session's saved events."""

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import session_events
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.core.link import step_in_full, timeline_of
from lamplighter.ports import Failure, is_id
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

_NO_STEP = "No step of that session has that id."


async def run_step(
    context: LinkContext, params: records.RunStepParams
) -> records.RunStepReturns | Refusal | Failure:
    """Give the step as the timeline shows it, with its call, result and words.

    The step is folded from its session's events as the stream folds them,
    so it is the same record the timeline gives. A step saved after the
    place the answer is read at is not there yet, and is `no_such`.
    """
    # An id the id rule refuses names no session the log could hold.
    if not is_id(params.session):
        return refusal("no_such", _NO_STEP)
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    parts = context.feed.parts
    read = await session_events(parts.log, parts.outside, params.session, head + 1)
    if isinstance(read, Failure):
        return read
    timeline = timeline_of(*read)
    step = next(
        (
            item
            for item in timeline.items
            if isinstance(item, records.StepItem) and item.id == params.step
        ),
        None,
    )
    if step is None:
        return refusal("no_such", _NO_STEP)
    summarized_by = context.own.get(RunRecordParts).summarized_by
    return step_in_full(step, read[1], summarized_by, head)
