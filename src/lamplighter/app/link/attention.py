"""The attention list, its mark, and the source that gives each open question."""

from collections.abc import Mapping

from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.core.link import attention_mark, attention_of, question_entry
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import (
    AttentionEntry,
    AttentionListParams,
    AttentionListReturns,
    CollectionName,
)


async def attention_now(context: LinkContext) -> tuple[AttentionEntry, ...] | Failure:
    """Give everything that needs you now, joined from every source, oldest first."""
    lists: list[tuple[AttentionEntry, ...]] = []
    for source in context.attention:
        entries = await source(context)
        if isinstance(entries, Failure):
            return entries
        lists.append(tuple(entries))
    return attention_of(lists)


async def attention_list(
    context: LinkContext, params: AttentionListParams
) -> AttentionListReturns | Failure:
    """Give the attention list, its mark, and the place in the log read at."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    entries = await attention_now(context)
    if isinstance(entries, Failure):
        return entries
    return AttentionListReturns(
        entries=entries, rev=attention_mark(entries), at_pos=at_pos
    )


async def open_questions(context: LinkContext) -> tuple[AttentionEntry, ...] | Failure:
    """Give an entry for each open question, in any session.

    A question is open only in a run that has not ended, so only the
    unfinished sessions are read, each as the feed has folded it. A
    question the feed has not reached yet comes with the feed's next batch,
    which works this list's mark out again.
    """
    infos = await context.log.sessions("unfinished")
    if isinstance(infos, Failure):
        return infos
    entries: list[AttentionEntry] = []
    for info in infos:
        found = await context.feed.fold_of(info.session_id)
        if isinstance(found, Failure):
            return found
        if found.question is not None:
            entries.append(question_entry(found.question))
    return tuple(entries)


async def _attention_rev(context: LinkContext) -> str | Failure:
    entries = await attention_now(context)
    if isinstance(entries, Failure):
        return entries
    return attention_mark(entries)


READS: Mapping[str, ReadHandler] = {"attention.list": attention_list}

MARKS: Mapping[CollectionName, MarkOf] = {"attention": _attention_rev}
