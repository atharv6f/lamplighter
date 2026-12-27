"""The reads `usage.chat` and `usage.answer`: what a chat, or one answer, took."""

from collections.abc import Iterable

from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import session_events
from lamplighter.app.link.wire_connectors import ConnectorParts
from lamplighter.app.link.wire_usage import UsageParts
from lamplighter.core.link import timeline_of
from lamplighter.core.link.chat_use import (
    MOST_ANSWERS,
    answers_of,
    made_in,
    said_to,
    sources_of,
    steps_of,
    totals_of,
)
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.timeline import Timeline
from lamplighter.ports import Event, Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal


async def usage_chat(
    context: LinkContext, params: records.UsageChatParams
) -> records.UsageChatReturns | Refusal | Failure:
    """Give what a chat made, read from and took, and what each answer cost.

    A chat whose first message still waits has done nothing yet, so it is
    `no_such` as one never saved is.
    """
    # Taken first: what is read after it is at least as new.
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    tally = await context.own.get(UsageParts).use.caught_up()
    if isinstance(tally, Failure):
        return tally
    read = await _timeline(context, params.session, head)
    if isinstance(read, Failure):
        return read
    timeline, events = read
    if timeline.fold.session is None:
        return refusal("no_such", "No session has that id.")
    created = await _created(context, events)
    if isinstance(created, Failure):
        return created
    answers = tally.answers(params.session)
    return records.UsageChatReturns(
        created=created,
        sources=sources_of(timeline.items, _accounts(context)),
        totals=totals_of(answers.values()),
        answers=answers_of(answers, timeline),
        more=max(0, len(answers) - MOST_ANSWERS),
        at_pos=head,
    )


async def usage_answer(
    context: LinkContext, params: records.UsageAnswerParams
) -> records.UsageAnswerReturns | Refusal | Failure:
    """Give what one answer made, read from and took, and where its time went."""
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    session_id = await context.log.session_of_run(params.run)
    if isinstance(session_id, Failure):
        return session_id
    tally = await context.own.get(UsageParts).use.caught_up()
    if isinstance(tally, Failure):
        return tally
    runs = () if session_id is None else tally.answers(session_id).get(params.run, ())
    if session_id is None or not runs:
        return refusal("no_such", "No run has that id.")
    read = await _timeline(context, session_id, head)
    if isinstance(read, Failure):
        return read
    timeline, events = read
    created = await _created(context, [e for e in events if e.run_id == params.run])
    if isinstance(created, Failure):
        return created
    own = [
        item
        for item in timeline.items
        if isinstance(item, records.StepItem) and item.run == params.run
    ]
    return records.UsageAnswerReturns(
        said=said_to(params.run, timeline),
        created=created,
        sources=sources_of(own, _accounts(context)),
        totals=totals_of([runs]),
        steps=steps_of(runs[0]),
        at_pos=head,
    )


async def _timeline(
    context: LinkContext, session_id: str, head: int
) -> tuple[Timeline, tuple[Event, ...]] | Failure:
    parts = context.feed.parts
    read = await session_events(parts.log, parts.outside, session_id, head + 1)
    if isinstance(read, Failure):
        return read
    fold, events = read
    return timeline_of(fold, events), events


async def _created(
    context: LinkContext, events: Iterable[Event]
) -> tuple[records.UseCreated, ...] | Failure:
    """Give what these events made that is still there, by its title now."""
    # A test's link may have no artifacts.
    parts = context.own.find(ArtifactParts)
    if parts is None:
        return ()
    found: list[records.UseCreated] = []
    for artifact_id in made_in(events):
        head = await parts.library.head(artifact_id)
        if isinstance(head, Failure):
            return head
        if head is not None and head.deleted_at is None:
            title = marked(head.title, "outside" if head.outside else "model")
            found.append(records.UseCreated(artifact=artifact_id, title=title))
    return tuple(found)


def _accounts(context: LinkContext) -> dict[str, str]:
    # A test's link may have no connectors.
    parts = context.own.find(ConnectorParts)
    if parts is None:
        return {}
    return {each.account.id: each.account.called for each in parts.accounts()}
