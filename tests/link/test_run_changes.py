"""`run.changes`: a run's actions as the action ledger has them."""

from lamplighter.app.link import LinkContext
from lamplighter.app.link.run_changes import run_changes
from lamplighter.ports import ChangeSet, Entry, Failure, PathChange
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.link.made_events import SESSION
from tests.link.run_record_kit import (
    LATER,
    SHELL,
    SHELL_LINE,
    WRITE,
    MadeUpPaths,
    made_action,
    record_context,
    saved_record,
)
from tests.link.test_session_reads import run


def _changes(context: LinkContext, run_id: str) -> records.RunChangesReturns:
    found = run(run_changes(context, records.RunChangesParams(run=run_id)))
    assert isinstance(found, records.RunChangesReturns), found
    return found


def test_a_runs_actions_are_given_oldest_first_from_the_ledger() -> None:
    record = saved_record((WRITE, "run-1"), (SHELL, "run-1"))
    rows = _changes(record_context(record), "run-1").changes
    assert [row.effect for row in rows] == [1, 2]
    write, shell = rows
    assert (write.step, write.tool, write.state) == (
        f"{SESSION}/2/0",
        "write_file",
        "intended",
    )
    assert (write.target.text, write.target.source) == ("file:notes.txt", "model")
    assert write.command is None
    assert shell.command is not None
    assert (shell.command.text, shell.command.source) == (SHELL_LINE, "model")


def test_a_skill_is_given_by_the_name_you_know_it_by() -> None:
    made = made_action(2, "propose_skill", "skill:short-letters", {})
    (row,) = _changes(record_context(saved_record((made, "run-1"))), "run-1").changes
    assert row.target.text == "short-letters"


def test_an_action_of_another_run_of_the_session_is_left_out() -> None:
    record = saved_record((WRITE, "run-1"), (LATER, "run-2"))
    first = _changes(record_context(record), "run-1").changes
    second = _changes(record_context(record), "run-2").changes
    assert [row.effect for row in first] == [1]
    assert [row.effect for row in second] == [2]


def test_an_intent_saved_after_the_head_read_is_left_out() -> None:
    record = saved_record((WRITE, "run-1"), (SHELL, "run-1"))
    head = record.events[-2].pos
    found = _changes(record_context(record, head_at=head), "run-1")
    assert [row.effect for row in found.changes] == [1]
    assert found.at_pos == head


def test_paths_are_counted_from_the_undo_recipe() -> None:
    record = saved_record((WRITE, "run-1"), (SHELL, "run-1"))
    two = ChangeSet(
        changes=(
            PathChange("a.txt", None, Entry("file")),
            PathChange("b.txt", Entry("file"), None),
        )
    )
    undoer = MadeUpPaths({1: two, 2: ChangeSet(reason="Made-up reason.")})
    rows = _changes(record_context(record, undoer), "run-1").changes
    assert [row.paths for row in rows] == [2, 0]


def test_no_work_folder_counts_no_path() -> None:
    record = saved_record(
        (WRITE, "run-1"),
    )
    assert [row.paths for row in _changes(record_context(record), "run-1").changes] == [
        0
    ]


def test_a_change_set_that_cannot_be_read_fails_the_read() -> None:
    record = saved_record(
        (WRITE, "run-1"),
    )
    failure = Failure("unavailable", "none", "Made-up read failure.", "test")
    context = record_context(record, MadeUpPaths({1: failure}))
    found = run(run_changes(context, records.RunChangesParams(run="run-1")))
    assert found == failure


def test_a_run_never_saved_is_no_such() -> None:
    record = saved_record(
        (WRITE, "run-1"),
    )
    params = records.RunChangesParams(run="run-none")
    found = run(run_changes(record_context(record), params))
    assert isinstance(found, Refusal) and found.reason == "no_such", found


def test_a_run_saved_after_the_head_read_is_no_such() -> None:
    record = saved_record((WRITE, "run-1"), (LATER, "run-2"))
    run_two_starts = next(e.pos for e in record.events if e.run_id == "run-2")
    context = record_context(record, head_at=run_two_starts - 1)
    params = records.RunChangesParams(run="run-2")
    found = run(run_changes(context, params))
    assert isinstance(found, Refusal) and found.reason == "no_such", found
