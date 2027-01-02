"""Works out the undo you asked about, and carries it out at your yes.

The `undo` command calls these, alone with the store's lock. The plan
you see is worked out from the folder as it is. At your yes it is worked
out again, and saved only when it is the plan you saw, so your yes never
covers a write you were not shown.
"""

from collections.abc import Sequence
from dataclasses import replace

from lamplighter.core.event_types import EFFECTS_UNDONE
from lamplighter.core.question import escaped
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.undo_pending import PendingUndo
from lamplighter.core.undo_plan import (
    UndoPlan,
    UndoScope,
    undo_plan,
    undo_scope,
    unsure_undos,
)
from lamplighter.core.undo_saved import plan_hash
from lamplighter.core.undo_step import UndoDeps, carry_out, save_undo, undo_refusal
from lamplighter.ports import (
    RUN_STARTED,
    ChangeSet,
    Effect,
    Entry,
    Event,
    Failure,
    JsonObject,
)

NOTHING_IN_SCOPE = "Nothing in that run changed anything that undo looks at."
NOTHING_IN_EFFECT = (
    "Effect {effect_id} has nothing to undo: it only read, it is an undo's own,"
    " it is undone already, it changed nothing, or it did not happen."
)
CUT_OFF = (
    "An undo of this session was cut off. It is finished now: {undone} put back,"
    " {left} left as they are. Run undo again to see what is left."
)
UNDONE = "Undo finished: {undone} put back, {left} left as they are."
STOPPED = "Stopped ({count}):"
STOPPED_ITEM = "  effect {effect_id} at {path}: {why}"
SAVED_NOT_FINISHED = (
    "Your yes is saved, and the next undo or chat of this session finishes it."
)
_SOURCE = "undo_offer"


async def cut_off_finished(session_id: str, deps: UndoDeps) -> str | None | Failure:
    """Finish an undo a kill cut off, and say so, or give None when there is none.

    It is finished before any new plan, from its own saved plan, with no
    new question: you said yes to it already.
    """
    events = await deps.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    if view.pending_undo is None:
        return None
    ended = await _carried_out(session_id, view, view.pending_undo, CUT_OFF, deps)
    return _still_saved(ended) if isinstance(ended, Failure) else ended


async def undo_offered(
    session_id: str, scope: UndoScope, deps: UndoDeps
) -> UndoPlan | Failure:
    """Give the plan of the undo you asked about, or why there is none.

    A refusal is `invalid_input` for a session, run or effect that is not
    there, or a scope with nothing to look at, and `conflict` while a run
    or an undo of the session is open.
    """
    planned = await undo_planned(session_id, scope, deps)
    if isinstance(planned, Failure) or planned.items:
        return planned
    if scope.effect_id is not None:
        return _refused(NOTHING_IN_EFFECT.format(effect_id=scope.effect_id))
    return _refused(NOTHING_IN_SCOPE)


async def undo_planned(
    session_id: str, scope: UndoScope, deps: UndoDeps
) -> UndoPlan | Failure:
    """Give the plan of the undo you asked about, with no item when nothing is in scope.

    A refusal is `invalid_input` for a session, run or effect that is not
    there, and `conflict` while a run or an undo of the session is open.
    """
    events = await deps.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    if not events:
        return _refused(f"There is no session {session_id}.")
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    refused = undo_refusal(view)
    if refused is not None:
        return Failure(kind="conflict", effect="none", message=refused, source=_SOURCE)
    rows = await deps.ledger.effects_of(session_id)
    if isinstance(rows, Failure):
        return rows
    named = named_effects(session_id, events, rows, scope)
    if isinstance(named, Failure):
        return named
    effects = undo_scope(named)
    if not effects:
        # Nothing to look at, so the folder is not walked.
        return UndoPlan(session_id=session_id, scope=scope, items=())
    return await _planned(session_id, scope, effects, unsure_undos(rows), deps)


async def undone_at_yes(
    session_id: str, shown: UndoPlan, deps: UndoDeps
) -> str | UndoPlan | Failure:
    """Carry out the plan you said yes to, and say how it ended.

    When the plan worked out now is not the one you saw, nothing is saved,
    and the new plan is given, to be shown with its own question.
    """
    again = await undo_offered(session_id, shown.scope, deps)
    if isinstance(again, Failure):
        return again
    if plan_hash(again) != plan_hash(shown):
        return again
    return await undone_as_planned(session_id, again, deps)


async def undone_as_planned(
    session_id: str, plan: UndoPlan, deps: UndoDeps
) -> str | Failure:
    """Save the plan, just worked out again as the one you saw, and carry it out.

    Every `Failure` comes from a store or from the undo's own steps, once
    the session is known to take the undo. One after the save says that
    your yes is saved, and that the next undo or chat finishes it.
    """
    events = await deps.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    saved = await save_undo(events, plan, deps)
    if isinstance(saved, Failure):
        return saved
    ended = await _finished_after_save(session_id, saved, deps)
    return _still_saved(ended) if isinstance(ended, Failure) else ended


def named_effects(
    session_id: str, events: Sequence[Event], rows: Sequence[Effect], scope: UndoScope
) -> tuple[Effect, ...] | Failure:
    """Give the session's rows the scope names, by the run each reply was in.

    A run is numbered from 1 by its `run_started`, as the footer prints it,
    and holds every seq from there up to the next run's start.
    """
    if scope.effect_id is not None:
        named = tuple(row for row in rows if row.effect_id == scope.effect_id)
        if not named:
            message = f"Session {session_id} has no effect {scope.effect_id}."
            return _refused(message)
        return named
    starts = [event.seq for event in events if event.type == RUN_STARTED]
    run = scope.run or 0
    if not 1 <= run <= len(starts):
        return _refused(f"Session {session_id} has no run {run}.")
    first = starts[run - 1]
    after = None if scope.and_later or run == len(starts) else starts[run]
    return tuple(
        row
        for row in rows
        if row.action.reply_seq >= first
        and (after is None or row.action.reply_seq < after)
    )


async def _planned(
    session_id: str,
    scope: UndoScope,
    effects: Sequence[Effect],
    unsure: frozenset[int],
    deps: UndoDeps,
) -> UndoPlan | Failure:
    changes: dict[int, ChangeSet] = {}
    for effect in effects:
        change_set = await deps.undoer.changes(effect)
        if isinstance(change_set, Failure):
            return change_set
        # A command that changed nothing has nothing to put back.
        if change_set != ChangeSet():
            changes[effect.effect_id] = change_set
    now = await deps.undoer.now()
    if isinstance(now, Failure):
        return now
    paths = [each.path for given in changes.values() for each in given.changes]
    beside = await _outside_now(paths, deps)
    left = [effect for effect in effects if effect.effect_id in changes]
    return undo_plan(session_id, scope, left, changes, now | beside, unsure)


async def _outside_now(paths: Sequence[str], deps: UndoDeps) -> dict[str, Entry]:
    # A folder of your Mac opened beside the work folder may be too large to
    # walk, so only what changed there is looked at, with the folder it is in.
    # Its paths are whole, from `/`, and no other's are.
    outside = [path for path in paths if path.startswith("/")]
    looked = sorted({*outside, *(path.rpartition("/")[0] for path in outside)})
    found = [(path, await deps.undoer.entry_of(path)) for path in looked]
    return {path: entry for path, entry in found if entry is not None}


async def _finished_after_save(
    session_id: str, saved: int, deps: UndoDeps
) -> str | Failure:
    events = await deps.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    if view.pending_undo is None:
        raise ValueError(f"the undo saved at seq {saved} is not pending")
    return await _carried_out(session_id, view, view.pending_undo, UNDONE, deps)


async def _carried_out(
    session_id: str, view: RunView, pending: PendingUndo, ending: str, deps: UndoDeps
) -> str | Failure:
    """Carry the pending undo out, and say what its `effects_undone` says.

    `ending` is the line of counts, to be filled in.
    """
    ended = await carry_out(session_id, view, pending, deps)
    if isinstance(ended, Failure):
        return ended
    after = await deps.log.read(session_id, view.last_seq)
    if isinstance(after, Failure):
        return after
    [undone] = [event for event in after if event.type == EFFECTS_UNDONE]
    return _ending_text(ending, undone.payload)


def _ending_text(ending: str, payload: JsonObject) -> str:
    """Give the counts, then each item that stopped, where and why.

    A stopped item may have put some of its paths back before it stopped,
    so it is named, and never only counted with what was left as it is.
    """
    undone, left = payload.get("undone"), payload.get("left")
    stopped = payload.get("stopped")
    if not isinstance(undone, list) or type(left) is not int:
        raise ValueError("effects_undone counts what it put back and what it left")
    if not isinstance(stopped, list):
        raise ValueError("effects_undone lists the items that stopped")
    lines = [ending.format(undone=len(undone), left=left)]
    if stopped:
        lines.append(STOPPED.format(count=len(stopped)))
    for item in stopped:
        if not isinstance(item, dict):
            raise ValueError("each stopped item is an object")
        lines.append(
            STOPPED_ITEM.format(
                effect_id=item.get("effect_id"),
                path=escaped(str(item.get("path"))),
                why=escaped(str(item.get("why"))),
            )
        )
    return "\n".join(lines)


def _still_saved(failure: Failure) -> Failure:
    # The undo is pending, so your yes is not lost: say where it goes on.
    return replace(failure, message=f"{failure.message} {SAVED_NOT_FINISHED}")


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
