"""The footer's line for a coding session's copy."""

import dataclasses

from lamplighter.core.copy_footer import copy_line
from lamplighter.core.run_view import SavedCopy
from lamplighter.ports import CheckOutcome, TestsOnTree, rules_hash
from tests.workspace_kit import CODE_RULES

ID = "w0123456789abcdef"
TREE = "t" * 40
RULES = CODE_RULES


def saved_with(file_count: int, added: int, removed: int) -> SavedCopy:
    return SavedCopy(
        ID, "c" * 40, TREE, (), file_count, added, removed, None, None, None
    )


def result_on(
    tree: str, outcome: CheckOutcome, missed: tuple[str, ...] | None, files: int
) -> TestsOnTree:
    return TestsOnTree(tree, rules_hash(RULES), outcome, True, missed, files)


def test_a_save_names_its_files_and_lines() -> None:
    assert copy_line(saved_with(6, 214, 9), None, RULES) == (
        f"[Workspace {ID}: 6 files, +214 -9. Tests: not run on this snapshot.]"
    )


def test_one_file_is_named_as_one() -> None:
    line = copy_line(saved_with(1, 2, 0), None, RULES)
    assert line.startswith(f"[Workspace {ID}: 1 file, +2 -0.")


def test_tests_on_this_save_s_tree_name_their_outcome_and_lines_not_run() -> None:
    tests = result_on(TREE, "pass", ("notes/search.py 41-44",), 1)
    assert copy_line(saved_with(6, 214, 9), tests, RULES) == (
        f"[Workspace {ID}: 6 files, +214 -9. Tests: pass on this snapshot."
        " Changed lines no test ran: notes/search.py 41-44.]"
    )


def test_every_changed_line_run_is_said_too() -> None:
    tests = result_on(TREE, "fail", (), 0)
    assert copy_line(saved_with(1, 2, 0), tests, RULES).endswith(
        "Tests: fail on this snapshot. Every changed function line ran.]"
    )


def test_no_line_seen_names_only_the_outcome() -> None:
    tests = result_on(TREE, "unknown", None, 0)
    assert copy_line(saved_with(1, 2, 0), tests, RULES).endswith(
        "+2 -0. Tests: unknown on this snapshot.]"
    )


def test_files_past_those_named_are_counted() -> None:
    tests = result_on(TREE, "pass", ("a.py 1", "b.py 2", "c.py 3"), 5)
    assert copy_line(saved_with(5, 9, 0), tests, RULES).endswith(
        "Changed lines no test ran: a.py 1; b.py 2; c.py 3; 2 more files.]"
    )


def test_one_file_past_those_named_is_counted_as_one() -> None:
    tests = result_on(TREE, "pass", ("a.py 1", "b.py 2", "c.py 3"), 4)
    assert copy_line(saved_with(4, 9, 0), tests, RULES).endswith(
        "c.py 3; 1 more file.]"
    )


def test_a_broken_rule_says_no_test_ran() -> None:
    tests = dataclasses.replace(result_on(TREE, "fail", None, 0), started=False)
    assert copy_line(saved_with(1, 2, 0), tests, RULES).endswith(
        "Tests: fail on this snapshot: the change breaks a rule of the tests"
        " check, so no test ran.]"
    )


def test_tests_on_another_tree_are_not_run_on_this_snapshot() -> None:
    tests = result_on("o" * 40, "pass", (), 0)
    assert copy_line(saved_with(1, 2, 0), tests, RULES).endswith(
        "Tests: not run on this snapshot.]"
    )


def test_tests_under_other_rules_are_not_run_on_this_snapshot() -> None:
    # A path the run's rules now protect may be one the change touched.
    tests = result_on(TREE, "pass", (), 0)
    now = dataclasses.replace(RULES, protected=(*RULES.protected, "notes"))
    assert copy_line(saved_with(1, 2, 0), tests, now).endswith(
        "Tests: not run on this snapshot.]"
    )


def test_tests_with_no_rules_now_are_not_run_on_this_snapshot() -> None:
    tests = result_on(TREE, "pass", (), 0)
    assert copy_line(saved_with(1, 2, 0), tests, None).endswith(
        "Tests: not run on this snapshot.]"
    )


def test_each_named_file_is_put_on_one_line() -> None:
    tests = result_on(TREE, "pass", ("a\nb.py 3", "[c].py 4"), 2)
    assert copy_line(saved_with(2, 2, 0), tests, RULES).endswith(
        "Changed lines no test ran: a b.py 3; (c).py 4.]"
    )


def test_a_failed_save_says_why_on_one_line() -> None:
    saved = SavedCopy(ID, None, None, (), 0, 0, 0, None, None, "The disk\nis [gone].")
    line = copy_line(saved, None, RULES)
    assert line == f"[Workspace {ID}: not saved: The disk is (gone).]"


def test_a_refused_tree_says_why_whatever_the_tests_said() -> None:
    saved = SavedCopy(
        ID, None, None, (), 0, 0, 0, None, "A link leaves the copy.", None
    )
    tests = result_on(TREE, "fail", None, 0)
    assert copy_line(saved, tests, RULES) == (
        f"[Workspace {ID}: not saved: A link leaves the copy.]"
    )


def test_a_failed_save_with_no_message_still_says_it_was_not_saved() -> None:
    saved = SavedCopy(ID, None, None, (), 0, 0, 0, None, None, "")
    assert copy_line(saved, None, RULES) == f"[Workspace {ID}: not saved.]"


def test_with_no_command_the_footer_says_nothing_of_tests() -> None:
    unknown = dataclasses.replace(RULES, command=())
    assert copy_line(saved_with(2, 5, 1), None, unknown) == (
        f"[Workspace {ID}: 2 files, +5 -1.]"
    )
