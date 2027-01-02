"""`run.changes`: what a run changed, from the action ledger, not the model."""

from collections.abc import Sequence

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.core.claim_check import SHELL
from lamplighter.core.event_types import TOOL_INTENT
from lamplighter.core.link import marked, own_change_record
from lamplighter.core.thing_touched import plain_target
from lamplighter.ports import Effect, Event, Failure, Undoer, page_change_of
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

_NO_RUN = "No run has that id."


async def run_changes(
    context: LinkContext, params: records.RunChangesParams
) -> records.RunChangesReturns | Refusal | Failure:
    """Give each action of the run as the ledger has it, oldest first.

    A run saved after the place the answer is read at is `no_such`.

    A run's actions are the rows its own intents name. Each row says how
    many paths it changed in the work folder, as its undo recipe gives
    them; a row whose recipe gives none, or none can be read, changed none
    that is known.
    """
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    session_id = await context.log.session_of_run(params.run)
    if isinstance(session_id, Failure):
        return session_id
    if session_id is None:
        return refusal("no_such", _NO_RUN)
    events = await context.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    # A run that started after the place read at is not there yet, as
    # `run.get` says too.
    if not any(e.run_id == params.run and e.pos <= head for e in events):
        return refusal("no_such", _NO_RUN)
    named = _effects_named(events, params.run, head)
    parts = context.own.get(RunRecordParts)
    effects = await parts.effects.effects_of(session_id)
    if isinstance(effects, Failure):
        return effects
    rows: list[records.ActionRow] = []
    for effect in effects:
        if effect.effect_id not in named:
            continue
        paths = await _paths(parts.undoer, effect)
        if isinstance(paths, Failure):
            return paths
        rows.append(_row(effect, paths))
    return records.RunChangesReturns(changes=tuple(rows), at_pos=head)


def _effects_named(events: Sequence[Event], run_id: str, head: int) -> set[int]:
    # The ledger rows the run's intents name, as of the place read at.
    named: set[int] = set()
    for event in events:
        effect = event.payload.get("effect_id")
        if event.pos > head or event.type != TOOL_INTENT or event.run_id != run_id:
            continue
        if isinstance(effect, int) and not isinstance(effect, bool):
            named.add(effect)
    return named


async def _paths(undoer: Undoer | None, effect: Effect) -> int | Failure:
    # How many paths undoing it would put back, which are the paths it
    # changed. A change set with a reason changed none that is known.
    if undoer is None:
        return 0
    found = await undoer.changes(effect)
    if isinstance(found, Failure):
        return found
    return len(found.changes)


def _row(effect: Effect, paths: int) -> records.ActionRow:
    # The target and a command came from the model's call.
    action = effect.action
    command = action.args.get("command") if action.tool == SHELL else None
    own = page_change_of(effect.undo)
    return records.ActionRow(
        effect=effect.effect_id,
        step=f"{action.session_id}/{action.reply_seq}/{action.call_index}",
        tool=action.tool,
        action_class=action.action_class,
        target=marked(plain_target(action.tool, action.target), "model"),
        command=marked(command, "model") if isinstance(command, str) else None,
        state=effect.state,
        outward=action.outward,
        seen_by_others=action.seen_by_others,
        paths=paths,
        own_change=None if own is None else own_change_record(own),
    )
