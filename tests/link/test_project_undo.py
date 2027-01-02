"""The fold's cases for an undo: the item it makes, and the steps it puts back."""

from dataclasses import replace

import pytest

from lamplighter.core.event_types import (
    EFFECTS_UNDONE,
    RUN_END,
    RUN_SEEN,
    TOOL_INTENT,
    TOOL_RESULT,
    UNDO_PLANNED,
)
from lamplighter.core.link import Folded, Outside, SessionFold, fold, new_fold
from lamplighter.core.link.project_undo import can_undo
from lamplighter.ports import Event, ToolCallPart, event_id_for
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import (
    ItemChange,
    RunChange,
    SessionKind,
    StepItem,
    UndoItem,
)
from tests.link.made_events import SESSION, Log, at
from tests.link.run_record_kit import DONE_RUN

EDIT = ToolCallPart(id="call-1", name="edit_file", arguments={"path": "notes.txt"})
WRITE = ToolCallPart(id="call-2", name="write_file", arguments={"path": "plan.txt"})
PLAN: JsonObject = {"plan": {"sha256": "a" * 64}, "plan_hash": "a" * 64}


def _changed(
    log: Log, write_class: str = "reversible_write", **result_of_write: JsonValue
) -> SessionFold:
    # A session whose ended run edited one file and wrote another, each a
    # row in the action ledger: 7 and 8.
    events = [log.started(), log.run(), log.asked_model(), log.replied(EDIT, WRITE)]
    for call, effect, action_class in (
        (EDIT, 7, "reversible_write"),
        (WRITE, 8, write_class),
    ):
        intent: JsonObject = {
            "call_id": call.id,
            "name": call.name,
            "action_class": action_class,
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
            **(result_of_write if call is WRITE else {}),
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


def test_a_run_whose_changes_can_be_put_back_can_be_undone_once_it_ends() -> None:
    state = _changed(Log())
    assert state.run is not None and state.run.can_undo


def test_a_run_whose_only_changes_cannot_be_put_back_cannot_be_undone() -> None:
    log = Log()
    state = _changed(log, write_class="irreversible")
    assert state.run is not None and state.run.can_undo
    planned = _planned(log, planned=1)
    folded = fold(fold(state, planned).fold, _undone(log, planned, undone=[7], left=0))
    # The edit was put back, and the other change can never be.
    [run] = [change.run for change in folded.changes if isinstance(change, RunChange)]
    assert not run.can_undo
    assert folded.fold.run is not None and not folded.fold.run.can_undo


def test_a_run_with_a_change_left_can_still_be_undone() -> None:
    log = Log()
    planned = _planned(log, planned=2)
    state = fold(_changed(log), planned).fold
    folded = fold(state, _undone(log, planned, undone=[8], left=1))
    # Nothing about the run changed, so it is not sent again.
    assert [c for c in folded.changes if isinstance(c, RunChange)] == []
    assert folded.fold.run is not None and folded.fold.run.can_undo


def _two_runs(log: Log) -> list[Event]:
    # A session whose first run edited a file, row 7, and whose second,
    # newest run wrote one, row 8. Both ended.
    events = [log.started()]
    for run_id, call, effect in (("run-1", EDIT, 7), ("run-2", WRITE, 8)):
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
        result: JsonObject = {"call_id": call.id, "text": "Made up.", "is_error": False}
        events.append(log.run(run_id))
        events += [
            replace(made, run_id=run_id)
            for made in (
                log.asked_model(),
                log.replied(call),
                log.in_run(TOOL_INTENT, intent),
                log.in_run(TOOL_RESULT, result),
                log.in_run(RUN_END, DONE_RUN),
            )
        ]
    return events


def _folded(events: list[Event]) -> Folded:
    folded = Folded(new_fold(SESSION, Outside()), (), True)
    for event in events:
        folded = fold(folded.fold, event)
        assert folded.placed, event.type
    return folded


def _runs_sent(folded: Folded) -> dict[str, bool]:
    return {
        change.run.id: change.run.can_undo
        for change in folded.changes
        if isinstance(change, RunChange)
    }


def test_an_undo_that_reaches_an_older_run_sends_it_again_as_done() -> None:
    log = Log()
    events = _two_runs(log)
    planned = _planned(log, planned=2)
    folded = _folded([*events, planned, _undone(log, planned, undone=[7, 8])])
    assert _runs_sent(folded) == {"run-2": False, "run-1": False}
    assert folded.fold.older_undoable == {}


def test_an_undo_of_the_newest_run_alone_leaves_the_older_one_as_it_was() -> None:
    log = Log()
    events = _two_runs(log)
    planned = _planned(log, planned=1)
    folded = _folded([*events, planned, _undone(log, planned, undone=[8])])
    assert _runs_sent(folded) == {"run-2": False}
    assert list(folded.fold.older_undoable) == ["run-1"]


def test_an_older_run_sent_again_keeps_its_seen_mark() -> None:
    log = Log()
    events = _two_runs(log)
    seen = log.side(RUN_SEEN, {"session": SESSION, "runs": ["run-1"]})
    planned = _planned(log, planned=1)
    folded = _folded([*events, seen, planned, _undone(log, planned, undone=[7])])
    [run] = [
        change.run
        for change in folded.changes
        if isinstance(change, RunChange) and change.run.id == "run-1"
    ]
    assert (run.can_undo, run.seen, run.state) == (False, True, "ended")


def test_a_run_that_cannot_be_undone_is_not_kept_once_another_starts() -> None:
    log = Log()
    events = _two_runs(log)
    planned = _planned(log, planned=1)
    # The first run's change is put back before the second run starts.
    first, second = events[:7], events[7:]
    folded = _folded([*first, planned, _undone(log, planned, undone=[7]), *second])
    assert folded.fold.older_undoable == {}


def test_a_command_with_a_copy_can_be_undone_until_it_is() -> None:
    log = Log()
    state = _changed(log, "irreversible", undo_kept=True)
    planned = _planned(log, planned=2)
    state = fold(state, planned).fold
    state = fold(state, _undone(log, planned, undone=[7], left=1)).fold
    # The edit is put back, and the command is left.
    assert state.run is not None and state.run.can_undo
    planned = _planned(log, planned=1)
    state = fold(state, planned).fold
    state = fold(state, _undone(log, planned, undone=[8])).fold
    assert state.run is not None and not state.run.can_undo


def test_only_the_command_with_a_copy_is_kept_for_an_undo() -> None:
    assert _changed(Log(), "irreversible", undo_kept=True).undo_kept == {8}


@pytest.mark.parametrize("write_class", ["irreversible", "compensable"])
@pytest.mark.parametrize("kind", ["coding", "review"])
def test_in_a_working_copy_only_a_change_of_an_account_can_be_undone(
    kind: SessionKind, write_class: str
) -> None:
    of_account = write_class == "compensable"
    state = _changed(Log(), write_class, undo_kept=not of_account)
    assert state.session is not None and state.run is not None
    assert can_undo(state, state.run.id)
    session = replace(state.session, session_kind=kind)
    assert can_undo(replace(state, session=session), state.run.id) is of_account
