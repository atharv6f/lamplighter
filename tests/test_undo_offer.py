"""Tests of the undo you ask about: its plan, its refusals, and its yes."""

import dataclasses
from pathlib import Path

from lamplighter.core.undo_offer import (
    CUT_OFF,
    NOTHING_IN_EFFECT,
    NOTHING_IN_SCOPE,
    UNDONE,
    cut_off_finished,
    named_effects,
    undo_offered,
    undone_at_yes,
)
from lamplighter.core.undo_plan import UndoPlan, UndoScope
from lamplighter.core.undo_saved import plan_hash
from lamplighter.ports import RUN_STARTED, Effect, Event, Failure
from tests.run_history import SESSION
from tests.undo_kit import RUN, Undoing, run, seed, tree, undoing

OLD = b"made-up old words\n"
NEW = b"made-up new words\n"


def one_command(tmp_path: Path) -> Undoing:
    """Give a session whose one command changed a.txt."""
    undo = undoing(tmp_path)
    (undo.work / "a.txt").write_bytes(OLD)
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW))
    return undo


def offered(undo: Undoing, scope: UndoScope = RUN) -> UndoPlan | Failure:
    return run(undo_offered(SESSION, scope, undo.undo_deps))


def shown(undo: Undoing, scope: UndoScope = RUN) -> UndoPlan:
    plan = offered(undo, scope)
    assert isinstance(plan, UndoPlan), plan
    return plan


def scope_of(run_number: int, and_later: bool = False) -> UndoScope:
    return UndoScope(run=run_number, and_later=and_later, effect_id=None)


def starts_at(undo: Undoing, *seqs: int) -> list[Event]:
    """Give the session's events with a `run_started` at each of `seqs`."""
    [started] = undo.of_type(RUN_STARTED)
    return [dataclasses.replace(started, seq=seq) for seq in seqs]


def three_commands(tmp_path: Path) -> Undoing:
    """Give three commands, whose replies are at seqs 101, 102 and 103."""
    undo = undoing(tmp_path)
    for name in ("a.txt", "b.txt", "c.txt"):
        undo.command(lambda work, name=name: (work / name).write_bytes(NEW))
    return undo


def reply_seqs(named: tuple[Effect, ...] | Failure) -> list[int]:
    assert not isinstance(named, Failure), named
    return [row.action.reply_seq for row in named]


def test_a_run_holds_the_replies_from_its_start_up_to_the_next_run(
    tmp_path: Path,
) -> None:
    undo = three_commands(tmp_path)
    events = starts_at(undo, 100, 102)
    rows = undo.rows()

    first = named_effects(SESSION, events, rows, scope_of(1))
    second = named_effects(SESSION, events, rows, scope_of(2))
    both = named_effects(SESSION, events, rows, scope_of(1, and_later=True))

    assert reply_seqs(first) == [101]
    assert reply_seqs(second) == [102, 103]
    assert reply_seqs(both) == [101, 102, 103]


def test_a_reply_before_the_first_run_is_in_no_run(tmp_path: Path) -> None:
    undo = three_commands(tmp_path)
    events = starts_at(undo, 102)

    named = named_effects(SESSION, events, undo.rows(), scope_of(1))

    assert reply_seqs(named) == [102, 103]


def test_a_run_that_is_not_there_is_refused_by_its_number(tmp_path: Path) -> None:
    undo = three_commands(tmp_path)
    events = starts_at(undo, 100, 102)

    for number in (0, 3):
        named = named_effects(SESSION, events, undo.rows(), scope_of(number))
        assert isinstance(named, Failure), named
        assert named.kind == "invalid_input"
        assert named.message == f"Session {SESSION} has no run {number}."


def test_an_effect_is_named_by_its_id_alone(tmp_path: Path) -> None:
    undo = three_commands(tmp_path)
    middle = undo.rows()[1]
    events = starts_at(undo, 100)
    scope = UndoScope(run=None, and_later=False, effect_id=middle.effect_id)

    assert named_effects(SESSION, events, undo.rows(), scope) == (middle,)

    missing = dataclasses.replace(scope, effect_id=999)
    refused = named_effects(SESSION, events, undo.rows(), missing)
    assert isinstance(refused, Failure), refused
    assert refused.kind == "invalid_input"
    assert refused.message == f"Session {SESSION} has no effect 999."


def test_the_plan_offered_is_the_one_the_folder_gives(tmp_path: Path) -> None:
    undo = one_command(tmp_path)

    plan = shown(undo)

    assert plan_hash(plan) == plan_hash(undo.plan())
    assert [item.heading for item in plan.items] == ["will_undo"]


def test_a_command_that_changed_nothing_is_left_out_of_the_plan(tmp_path: Path) -> None:
    undo = one_command(tmp_path)
    [changed] = undo.rows()
    undo.command(lambda work: (work / "a.txt").read_bytes())

    assert [item.effect_id for item in shown(undo).items] == [changed.effect_id]


def test_a_session_that_is_not_there_is_refused(tmp_path: Path) -> None:
    undo = one_command(tmp_path)

    refused = run(undo_offered("sess-made-up", RUN, undo.undo_deps))

    assert isinstance(refused, Failure), refused
    assert refused.kind == "invalid_input"
    assert refused.message == "There is no session sess-made-up."


def test_a_run_with_nothing_to_look_at_is_refused(tmp_path: Path) -> None:
    undo = one_command(tmp_path)
    # A second run, after the reply of the command: the command's row is
    # in it, and run 1 alone holds nothing.
    earlier = len(undo.history.events)
    undo.history.start(native_id="m2", run_id="run-2").answered()
    seed(undo.loop, undo.history.events[earlier:])

    refused = offered(undo, scope_of(1))

    assert isinstance(refused, Failure), refused
    assert refused.kind == "invalid_input"
    assert refused.message == NOTHING_IN_SCOPE


def test_a_session_with_a_run_working_is_a_conflict(tmp_path: Path) -> None:
    undo = one_command(tmp_path)
    earlier = len(undo.history.events)
    undo.history.start(native_id="m2", run_id="run-2")
    seed(undo.loop, undo.history.events[earlier:])

    refused = offered(undo)

    assert isinstance(refused, Failure), refused
    assert refused.kind == "conflict"
    assert refused.message.startswith("This session has a run working.")


def test_a_session_with_an_undo_pending_is_a_conflict(tmp_path: Path) -> None:
    undo = one_command(tmp_path)
    undo.saved(undo.plan())

    refused = offered(undo)

    assert isinstance(refused, Failure), refused
    assert refused.kind == "conflict"
    assert refused.message == "An earlier undo of this session is not finished yet."


def test_a_yes_to_the_plan_shown_puts_the_folder_back(tmp_path: Path) -> None:
    undo = one_command(tmp_path)
    plan = shown(undo)

    ended = run(undone_at_yes(SESSION, plan, undo.undo_deps))

    assert ended == UNDONE.format(undone=1, left=0)
    assert (undo.work / "a.txt").read_bytes() == OLD
    [planned] = undo.of_type("undo_planned")
    assert planned.payload["plan_hash"] == plan_hash(plan)
    assert len(undo.of_type("effects_undone")) == 1


def test_a_yes_counts_what_it_left(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    (undo.work / "a.txt").write_bytes(OLD)
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW))
    undo.command(lambda work: (work / "b.txt").write_bytes(NEW))
    # b.txt changed after its command, so only a.txt is put back.
    (undo.work / "b.txt").write_bytes(b"made-up words you wrote\n")
    plan = shown(undo)

    ended = run(undone_at_yes(SESSION, plan, undo.undo_deps))

    assert ended == UNDONE.format(undone=1, left=1)
    assert (undo.work / "a.txt").read_bytes() == OLD


def test_a_folder_changed_after_the_plan_gives_the_new_plan_and_saves_nothing(
    tmp_path: Path,
) -> None:
    undo = one_command(tmp_path)
    plan = shown(undo)
    (undo.work / "a.txt").write_bytes(b"made-up words you wrote\n")
    before = tree(undo.work)

    ended = run(undone_at_yes(SESSION, plan, undo.undo_deps))

    assert isinstance(ended, UndoPlan), ended
    assert plan_hash(ended) != plan_hash(plan)
    assert [item.heading for item in ended.items] == ["changed_since"]
    assert undo.of_type("undo_planned") == []
    assert tree(undo.work) == before


def test_a_run_started_after_the_plan_refuses_the_yes(tmp_path: Path) -> None:
    undo = one_command(tmp_path)
    plan = shown(undo)
    earlier = len(undo.history.events)
    undo.history.start(native_id="m2", run_id="run-2")
    seed(undo.loop, undo.history.events[earlier:])

    refused = run(undone_at_yes(SESSION, plan, undo.undo_deps))

    assert isinstance(refused, Failure), refused
    assert refused.kind == "conflict"
    assert undo.of_type("undo_planned") == []
    assert (undo.work / "a.txt").read_bytes() == NEW


def test_with_no_undo_pending_nothing_is_finished(tmp_path: Path) -> None:
    undo = one_command(tmp_path)

    assert run(cut_off_finished(SESSION, undo.undo_deps)) is None
    assert (undo.work / "a.txt").read_bytes() == NEW


def test_an_undo_cut_off_after_its_yes_is_finished_from_its_saved_plan(
    tmp_path: Path,
) -> None:
    undo = one_command(tmp_path)
    # Saved at the yes, then killed before any write.
    undo.saved(undo.plan())

    ended = run(cut_off_finished(SESSION, undo.undo_deps))

    assert ended == CUT_OFF.format(undone=1, left=0)
    assert (undo.work / "a.txt").read_bytes() == OLD
    assert len(undo.of_type("effects_undone")) == 1
    # Finished once: a second look finds nothing pending.
    assert run(cut_off_finished(SESSION, undo.undo_deps)) is None


def test_a_cut_off_undo_is_finished_as_planned_not_as_the_folder_is_now(
    tmp_path: Path,
) -> None:
    undo = undoing(tmp_path)
    (undo.work / "a.txt").write_bytes(OLD)
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW))
    undo.saved(undo.plan())
    # A file the plan never saw: finishing writes only the plan's paths.
    (undo.work / "made-up.txt").write_bytes(NEW)

    ended = run(cut_off_finished(SESSION, undo.undo_deps))

    assert ended == CUT_OFF.format(undone=1, left=0)
    assert (undo.work / "a.txt").read_bytes() == OLD
    assert (undo.work / "made-up.txt").read_bytes() == NEW


def test_an_effect_with_nothing_to_undo_is_refused_by_its_id(tmp_path: Path) -> None:
    undo = one_command(tmp_path)
    [row] = undo.rows()
    ended = run(undone_at_yes(SESSION, shown(undo), undo.undo_deps))
    assert ended == UNDONE.format(undone=1, left=0)
    scope = UndoScope(run=None, and_later=False, effect_id=row.effect_id)

    refused = offered(undo, scope)

    assert isinstance(refused, Failure), refused
    assert refused.kind == "invalid_input"
    assert refused.message == NOTHING_IN_EFFECT.format(effect_id=row.effect_id)
