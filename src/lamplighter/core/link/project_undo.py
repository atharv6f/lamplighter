"""The fold's cases for an undo: the plan you said yes to, and what it put back.

The `undo` item is made when the plan is saved and finished when the undo
ends. Its id is the one the log gives its `undo_planned` event, derived
from that event's seq, which `effects_undone` names, so both events change
the one item. Each change the undo put back
is shown on its own step, in the state `undone`.
"""

from dataclasses import replace
from typing import TypeGuard

from lamplighter.core.kind_of_yes import CANNOT_UNDO
from lamplighter.core.link.session_fold import Folded, SessionFold
from lamplighter.ports import Event, event_id_for
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonValue

# The states of a change that an undo may still put back: one that ran,
# and one cut off that may have run, which the undo checks before it acts.
_MAY_PUT_BACK: tuple[records.StepState, ...] = ("done", "unknown")


def undo_planned(fold: SessionFold, event: Event) -> Folded | None:
    """Make the undo item, with nothing put back yet.

    A plan saved before the plan's count was saved with it makes no item
    here: its item is made when the undo ends, which gives the count.
    """
    planned = event.payload.get("planned", None)
    if planned is None:
        return Folded(replace(fold, undo=None), (), True)
    if not _count(planned):
        return None
    undo = records.UndoItem(
        id=event_id_for(fold.session_id, event.seq),
        at=event.at,
        planned=planned,
        undone=(),
        finished=False,
    )
    change = records.ItemChange(session=fold.session_id, item=undo)
    return Folded(replace(fold, undo=undo), (change,), True)


def effects_undone(fold: SessionFold, event: Event) -> Folded | None:
    """Finish the undo item with what it put back, and mark each such step undone."""
    payload = event.payload
    planned_seq, undone, left = (
        payload.get(key) for key in ("planned_seq", "undone", "left")
    )
    if not _count(planned_seq) or not _count(left) or not isinstance(undone, list):
        return None
    effects = [effect for effect in undone if _count(effect)]
    if len(effects) != len(undone):
        return None
    undo = _finished(fold, event, planned_seq, tuple(effects), left)
    changes: list[records.Change] = [
        records.ItemChange(session=fold.session_id, item=undo)
    ]
    changed = dict(fold.changed)
    for effect in effects:
        step = changed.get(effect)
        if step is not None:
            changed[effect] = replace(step, state="undone")
            changes.append(
                records.ItemChange(session=fold.session_id, item=changed[effect])
            )
    moved = replace(fold, undo=None, changed=changed)
    run = moved.run
    if run is not None and run.can_undo != can_undo(moved, run.id):
        run = replace(run, can_undo=not run.can_undo)
        moved = replace(moved, run=run)
        changes.append(records.RunChange(run=run))
    return _older_put_back(moved, changes)


def _older_put_back(fold: SessionFold, changes: list[records.Change]) -> Folded:
    # An undo can reach back past the newest run. Each older run it left
    # with nothing to put back is sent again, so no client offers an undo
    # that has nothing to do, and the fold stops keeping it.
    kept: dict[records.RunId, records.Run] = {}
    for run_id, run in fold.older_undoable.items():
        if can_undo(fold, run_id):
            kept[run_id] = run
        else:
            changes.append(records.RunChange(run=replace(run, can_undo=False)))
    return Folded(replace(fold, older_undoable=kept), tuple(changes), True)


def can_undo(fold: SessionFold, run_id: records.RunId) -> bool:
    """Say whether any change the run made can still be put back.

    Only the steps of changes count, each kept by its row in the action
    ledger, and only a kind of change an undo can put back, or a command with
    a copy of what it changed. A command that gave an error may have changed
    something before it did.
    """
    return any(
        step.run == run_id
        and (
            _command_kept(fold, step)
            if effect in fold.undo_kept
            else _kind_put_back(fold, step)
        )
        for effect, step in fold.changed.items()
    )


def _command_kept(fold: SessionFold, step: records.StepItem) -> bool:
    return step.state != "undone" and not _in_a_copy(fold)


def _kind_put_back(fold: SessionFold, step: records.StepItem) -> bool:
    if step.state not in _MAY_PUT_BACK or step.action_class in CANNOT_UNDO:
        return False
    return step.action_class != "reversible_write" or not _in_a_copy(fold)


def _in_a_copy(fold: SessionFold) -> bool:
    # The undo puts back the work folder, and leaves the files of a repository's
    # working copy alone: you review those changes as a whole, or drop them.
    session = fold.session
    return session is not None and session.session_kind in ("coding", "review")


def _finished(
    fold: SessionFold,
    event: Event,
    planned_seq: int,
    undone: tuple[int, ...],
    left: int,
) -> records.UndoItem:
    # The item its plan made, finished. A plan saved without its count
    # made none, so the item is made here, at the time the undo ended.
    item_id = event_id_for(fold.session_id, planned_seq)
    made = fold.undo if fold.undo is not None and fold.undo.id == item_id else None
    at = event.at if made is None else made.at
    return records.UndoItem(
        id=item_id,
        at=at,
        planned=len(undone) + left,
        undone=undone,
        finished=True,
    )


def _count(value: JsonValue) -> TypeGuard[int]:
    # A whole number of zero or more, and not a bool, which Python counts as one.
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0
