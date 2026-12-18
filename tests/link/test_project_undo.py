"""The fold's cases for an undo: the item it makes, and the steps it puts back."""

import pytest

from lamplighter.core.event_types import (
    EFFECTS_UNDONE,
    RUN_END,
    TOOL_INTENT,
    TOOL_RESULT,
    UNDO_PLANNED,
)
from lamplighter.core.link import Folded, Outside, SessionFold, fold, new_fold
from lamplighter.ports import Event, ToolCallPart, event_id_for
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import ItemChange, StepItem, UndoItem
from tests.link.made_events import SESSION, Log, at
from tests.link.run_record_kit import DONE_RUN

EDIT = ToolCallPart(id="call-1", name="edit_file", arguments={"path": "notes.txt"})
WRITE = ToolCallPart(id="call-2", name="write_file", arguments={"path": "plan.txt"})
PLAN: JsonObject = {"plan": {"sha256": "a" * 64}, "plan_hash": "a" * 64}


def _changed(log: Log) -> SessionFold:
    # A session whose ended run edited one file and wrote another, each a
    # row in the action ledger: 7 and 8.
    events = [log.started(), log.run(), log.asked_model(), log.replied(EDIT, WRITE)]
    for call, effect in ((EDIT, 7), (WRITE, 8)):
        intent: JsonObject = {
            "call_id": call.id,
            "name": call.name,
            "action_class": "reversible_write",
            "outward": False,
            "seen_by_others": False,
            "decision": "allow",
            "rule_id": "allow_edits",
            "target": "notes.txt",
            "effect_id": effect,
        }
        result: JsonObject = {
            "call_id": call.id,
            "text": "Made-up output.",
            "is_error": False,
        }
        events += [log.in_run(TOOL_INTENT, intent), log.in_run(TOOL_RESULT, result)]
    events.append(log.in_run(RUN_END, DONE_RUN))
    state = new_fold(SESSION, Outside())
    for event in events:
        folded = fold(state, event)
        assert folded.placed, event.type
        state = folded.fold
    return state


def _planned(log: Log, **more: JsonValue) -> Event:
    return log.own(UNDO_PLANNED, {**PLAN, "answered_by": "you", **more})


def _undone(log: Log, planned: Event, **more: JsonValue) -> Event:
    payload: JsonObject = {
        "planned_seq": planned.seq,
        "plan_hash": "a" * 64,
        "undone": [7, 8],
        "stopped": [],
        "scope": {"kind": "run"},
        "left": 0,
    }
    return log.own(EFFECTS_UNDONE, {**payload, **more})


def _items[T](folded: Folded, kind: type[T]) -> list[T]:
    return [
        change.item
        for change in folded.changes
        if isinstance(change, ItemChange) and isinstance(change.item, kind)
    ]


def test_a_saved_plan_makes_the_undo_item_with_nothing_put_back_yet() -> None:
    log = Log()
    state = _changed(log)
    planned = _planned(log, planned=2)
    folded = fold(state, planned)
    assert folded.placed
    assert _items(folded, UndoItem) == [
        UndoItem(
            id=event_id_for(SESSION, planned.seq),
            at=planned.at,
            planned=2,
            undone=(),
            finished=False,
        )
    ]


def test_the_undos_end_finishes_the_same_item_and_marks_each_step_undone() -> None:
    log = Log()
    planned = _planned(log, planned=2)
    state = fold(_changed(log), planned).fold
    folded = fold(state, _undone(log, planned, undone=[8], left=1))
    assert _items(folded, UndoItem) == [
        UndoItem(
            id=event_id_for(SESSION, planned.seq),
            at=planned.at,
            planned=2,
            undone=(8,),
            finished=True,
        )
    ]
    # Only the write was put back: the edit's step keeps its state.
    [step] = _items(folded, StepItem)
    assert (step.tool, step.state) == ("write_file", "undone")


def test_a_plan_saved_without_its_count_gets_its_item_at_the_undos_end() -> None:
    log = Log()
    planned = _planned(log)
    before = fold(_changed(log), planned)
    assert before.placed and _items(before, UndoItem) == []
    ended = _undone(log, planned, undone=[7], left=1)
    folded = fold(before.fold, ended)
    assert _items(folded, UndoItem) == [
        UndoItem(
            id=event_id_for(SESSION, planned.seq),
            at=at(ended.pos),
            planned=2,
            undone=(7,),
            finished=True,
        )
    ]


def test_an_undo_cut_off_by_a_kill_stays_unfinished() -> None:
    log = Log()
    state = fold(_changed(log), _planned(log, planned=2)).fold
    assert state.undo is not None and not state.undo.finished


@pytest.mark.parametrize("more", [{"planned": -1}, {"planned": True}, {"planned": "2"}])
def test_a_plan_whose_count_does_not_fit_is_not_placed(
    more: dict[str, JsonValue],
) -> None:
    log = Log()
    assert not fold(_changed(log), _planned(log, **more)).placed


@pytest.mark.parametrize(
    "more",
    [{"undone": [7, "8"]}, {"undone": None}, {"left": None}, {"planned_seq": 0.5}],
)
def test_an_end_that_does_not_fit_is_not_placed(more: dict[str, JsonValue]) -> None:
    log = Log()
    planned = _planned(log, planned=2)
    state = fold(_changed(log), planned).fold
    assert not fold(state, _undone(log, planned, **more)).placed
