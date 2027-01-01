"""The attention list, its mark, its open questions, and putting an entry off."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from lamplighter.app.link.act_runner import ActRow, Plan, Saved
from lamplighter.app.link.attention_sessions import counted_now
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.core.link import (
    attention_mark,
    attention_of,
    question_entry,
    with_put_off,
)
from lamplighter.ports import (
    ActChange,
    Failure,
    PutOffRow,
    PutOffStore,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    AttentionBringBackParams,
    AttentionBringBackReturns,
    AttentionEntry,
    AttentionListParams,
    AttentionListReturns,
    AttentionPutOffParams,
    AttentionPutOffReturns,
    CollectionName,
    Question,
)

NOT_TO_COME = "Put it off until a time to come."
NOTHING_NEEDS_YOU = "Nothing that needs you has that id."


@dataclass(frozen=True)
class PutOffParts:
    """What the attention list reads of its own: what you put off."""

    store: PutOffStore


async def attention_now(context: LinkContext) -> tuple[AttentionEntry, ...] | Failure:
    """Give everything that needs you now, joined from every source, oldest first."""
    lists: list[tuple[AttentionEntry, ...]] = []
    for source in context.attention:
        entries = await source(context)
        if isinstance(entries, Failure):
            return entries
        lists.append(tuple(entries))
    joined = attention_of(lists)
    parts = context.own.find(PutOffParts)
    # A link with no store of its own, such as a test's, has nothing put off.
    if parts is None:
        return joined
    rows = await parts.store.after(utc_text(context.clock.now()))
    return rows if isinstance(rows, Failure) else with_put_off(joined, rows)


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
    """Give an entry for each open question, in any session."""
    questions = await questions_now(context)
    if isinstance(questions, Failure):
        return questions
    return tuple(question_entry(each) for each in questions)


async def questions_now(context: LinkContext) -> tuple[Question, ...] | Failure:
    """Give each open question, in any session.

    Each session is as the feed has folded it. What the feed has not reached
    yet comes with its next batch, which works this list's mark out again.
    """
    folds = await counted_now(context)
    if isinstance(folds, Failure):
        return folds
    return tuple(fold.question for fold in folds if fold.question)


async def attention_put_off(
    context: LinkContext, params: AttentionPutOffParams, client: str
) -> Plan | Refusal | Failure:
    """Plan one entry put off until a time to come."""
    del client
    until = _saved_form(params.until)
    if until is None or until <= utc_text(context.clock.now()):
        return refusal("bad_request", NOT_TO_COME)
    entry = await _entry(context, params.entry)
    if not isinstance(entry, AttentionEntry):
        return entry
    row = PutOffRow(entry_id=entry.id, since=entry.since, until=until)
    return Plan(
        Saved(ActChange(put_off=(row,)), AttentionPutOffReturns(at_pos=0)), state=""
    )


async def attention_bring_back(
    context: LinkContext, params: AttentionBringBackParams, client: str
) -> Plan | Refusal | Failure:
    """Plan one entry brought back now. One that was not put off stays as it is."""
    del client
    entry = await _entry(context, params.entry)
    if not isinstance(entry, AttentionEntry):
        return entry
    change = ActChange(bring_back=(entry.id,))
    return Plan(Saved(change, AttentionBringBackReturns(at_pos=0)), state="")


def _saved_form(time: str) -> str | None:
    # The client makes this time itself, so it may write it in any ISO form.
    # The one saved form is what lets two times be compared as text.
    try:
        moment = datetime.fromisoformat(time)
    except ValueError:
        return None
    return None if moment.tzinfo is None else utc_text(moment)


async def _entry(
    context: LinkContext, entry_id: str
) -> AttentionEntry | Refusal | Failure:
    entries = await attention_now(context)
    if isinstance(entries, Failure):
        return entries
    for entry in entries:
        if entry.id == entry_id:
            return entry
    return refusal("no_such", NOTHING_NEEDS_YOU)


async def _attention_rev(context: LinkContext) -> str | Failure:
    entries = await attention_now(context)
    if isinstance(entries, Failure):
        return entries
    return attention_mark(entries)


READS: Mapping[str, ReadHandler] = {"attention.list": attention_list}

ACTS: Mapping[str, ActRow] = {
    "attention.put_off": ActRow(handler=attention_put_off),
    "attention.bring_back": ActRow(handler=attention_bring_back),
}

MARKS: Mapping[CollectionName, MarkOf] = {"attention": _attention_rev}
