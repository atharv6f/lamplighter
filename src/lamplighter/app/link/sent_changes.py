"""`sent.list` and `sent.get`: what left this Mac, and who said yes to it."""

from collections.abc import Sequence

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import session_events
from lamplighter.app.link.row_cursor import row_before
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.core.accounts import is_connector_name, server_of
from lamplighter.core.link import marked, timeline_of
from lamplighter.core.undo_plan import COMPENSATE
from lamplighter.ports import Effect, Failure, JsonObject, left_this_mac
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import PAGE, Refusal, refusal

NOT_THERE = "Nothing that left this Mac has that id."
BAD_LIMIT = "limit: must be 1 or more."
# The arguments that say what a change is about, the plainest first.
_ABOUT = ("subject", "summary", "title", "name")
_TO = ("to", "channel_id", "repo")


async def sent_list(
    context: LinkContext, params: records.SentListParams
) -> records.SentListReturns | Refusal | Failure:
    """Give a page of what left this Mac, newest first.

    A rehearsal of a job does nothing in the world, so its rows are left
    out, and a page can be shorter than was asked for.
    """
    limit = PAGE if params.limit is None else min(params.limit, PAGE)
    if limit < 1:
        return refusal("bad_request", BAD_LIMIT)
    before = row_before(params.cursor)
    if isinstance(before, Refusal):
        return before
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    ledger = context.own.get(RunRecordParts).effects
    # One past the page says whether there is more.
    found = await ledger.went_out(before, limit + 1)
    if isinstance(found, Failure):
        return found
    page = found[:limit]
    changes = await _shown(context, page, head)
    if isinstance(changes, Failure):
        return changes
    return records.SentListReturns(
        changes=tuple(changes),
        next=str(page[-1].effect_id) if len(found) > limit else None,
        at_pos=head,
    )


async def sent_get(
    context: LinkContext, params: records.SentGetParams
) -> records.SentGetReturns | Refusal | Failure:
    """Give one change that left this Mac."""
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    effect = await context.own.get(RunRecordParts).effects.effect(params.effect)
    if isinstance(effect, Failure):
        return effect
    if effect is None or not left_this_mac(effect):
        return refusal("no_such", NOT_THERE)
    changes = await _shown(context, (effect,), head)
    if isinstance(changes, Failure):
        return changes
    if not changes:
        return refusal("no_such", NOT_THERE)
    return records.SentGetReturns(change=changes[0], at_pos=head)


async def _shown(
    context: LinkContext, effects: Sequence[Effect], head: int
) -> list[records.SentChange] | Failure:
    """Give each effect with what its session's events say of its step.

    A session is read once, however many of the effects are its own.
    """
    timelines: dict[str, _Told] = {}
    shown: list[records.SentChange] = []
    for effect in effects:
        session_id = effect.action.session_id
        if session_id not in timelines:
            told = await _told(context, session_id, head)
            if isinstance(told, Failure):
                return told
            timelines[session_id] = told
        change = _change(effect, timelines[session_id])
        if change is not None:
            shown.append(change)
    return shown


class _Told:
    """What one session's events say of its steps, by the step's id."""

    def __init__(self, session: records.Session | None, items: Sequence[object]):
        self.session = session
        self.steps = {i.id: i for i in items if isinstance(i, records.StepItem)}
        self.questions: dict[str, records.Question] = {}
        for item in items:
            if isinstance(item, records.Question):
                for each in (item, *(item.also or ())):
                    self.questions[each.step] = item


async def _told(context: LinkContext, session_id: str, head: int) -> _Told | Failure:
    parts = context.feed.parts
    read = await session_events(parts.log, parts.outside, session_id, head + 1)
    if isinstance(read, Failure):
        return read
    timeline = timeline_of(*read)
    return _Told(timeline.fold.session, timeline.items)


def _change(effect: Effect, told: _Told) -> records.SentChange | None:
    """Give the row, or None for one of a rehearsal or saved after the place read at."""
    action = effect.action
    step = told.steps.get(f"{action.session_id}/{action.reply_seq}/{action.call_index}")
    job = None if told.session is None else told.session.job
    if step is None or (job is not None and job.rehearsal):
        return None
    question = told.questions.get(step.id)
    # Marked as the model's also when you changed the call, since what is known
    # here is that something in it is yours, and not which part.
    about, to = _first(action.args, _ABOUT), _first(action.args, _TO)
    return records.SentChange(
        effect=effect.effect_id,
        session=action.session_id,
        run=step.run,
        step=step.id,
        at=effect.finished_at or effect.begun_at,
        tool=action.tool,
        label=step.label,
        account=server_of(action.tool) if is_connector_name(action.tool) else None,
        about=None if about is None else marked(about, "model"),
        to=None if to is None else marked(to, "model"),
        job=job,
        yes=_yes_given(step, question),
        asked_at=None if question is None else question.at,
        yes_at=None if question is None else question.ended_at,
        changed=bool(step.changed),
        state=effect.state,
        can_undo=can_undo(effect),
        undone_at=effect.undone_at,
    )


def _yes_given(
    step: records.StepItem, question: records.Question | None
) -> records.YesGiven:
    if step.decision != "ask":
        return "not_asked"
    signed = question is not None and question.answered_with == "signature"
    return "touch" if signed else "press"


def can_undo(effect: Effect) -> bool:
    """Say whether an undo of the change can be asked for."""
    # Only a call of the account's own puts back what was made in it. A row
    # whose outcome isn't known has nothing an undo could be sure of.
    happened = effect.state in ("done", "resolved")
    recipe = effect.undo
    return happened and recipe is not None and recipe.get("kind") == COMPENSATE


def _first(arguments: JsonObject, names: Sequence[str]) -> str | None:
    """Give the first of these arguments that holds words, a list's joined."""
    for name in names:
        value = arguments.get(name)
        words = value if isinstance(value, list) else [value]
        texts = [each for each in words if isinstance(each, str) and each.strip()]
        if texts:
            return ", ".join(texts)
    return None
