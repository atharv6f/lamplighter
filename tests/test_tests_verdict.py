"""The tests check's verdict: the change's rules first, then how the tests ended."""

import dataclasses

import pytest

from lamplighter.ports import (
    MOST_EVIDENCE,
    MOST_EVIDENCE_CHARS,
    ChangedFile,
    CheckVerdict,
    Evidence,
    LinesSeen,
    Snapshot,
    TestEnd,
    TestReport,
    TestRules,
    TestsOnTree,
    TreeEntry,
    footer_result,
    lines_not_run,
    rules_hash,
    summary_counts_failures,
    verdict_before_tests,
    verdict_on_tests,
    verdict_problems,
)
from tests.workspace_kit import CODE_RULES, REVIEW_RULES

BASE = (
    TreeEntry("100644", "blob", "a" * 40, "README.md"),
    TreeEntry("100644", "blob", "a" * 40, "shop/prices.py"),
    TreeEntry("100644", "blob", "a" * 40, "tests/test_prices.py"),
)
PASSED = TestReport("exited", 0, "3 passed in 0.05s\n", None, 900)


def snapshot(
    *files: ChangedFile,
    diff_text: str = "",
    not_plain_python: tuple[str, ...] = (),
    problem: str | None = None,
) -> Snapshot:
    """Give a saved snapshot of these changed files, one line added in each."""
    return Snapshot(
        commit=None if problem else "c" * 40,
        tree=None if problem else "d" * 40,
        files=files,
        added=len(files),
        removed=0,
        diff_text=diff_text,
        diff_cut=False,
        problem=problem,
        not_plain_python=not_plain_python,
    )


def added(path: str) -> ChangedFile:
    return ChangedFile(path, "added", 1, 0, 10)


def modified(path: str) -> ChangedFile:
    return ChangedFile(path, "modified", 1, 0, 10)


def judged(
    saved: Snapshot,
    report: TestReport | None = PASSED,
    rules: TestRules = CODE_RULES,
) -> CheckVerdict:
    """Give the verdict on the made-up base, checking it keeps every verdict rule."""
    verdict = verdict_on_tests(saved, report, rules, BASE)
    assert verdict_problems(verdict) == []
    return verdict


def texts(verdict: CheckVerdict) -> list[tuple[str, str]]:
    return [(item.kind, item.text) for item in verdict.evidence]


def test_a_change_to_a_protected_file_fails_though_the_tests_pass() -> None:
    verdict = judged(snapshot(modified("tests/test_prices.py")))
    assert verdict.outcome == "fail"
    assert texts(verdict) == [
        ("value", "tests/test_prices.py is protected and was changed.")
    ]


def test_a_protected_file_deleted_or_in_another_case_fails() -> None:
    gone = ChangedFile("Tests/test_prices.py", "deleted", 0, 3, 0)
    assert judged(snapshot(gone)).outcome == "fail"


def test_a_new_file_in_a_protected_folder_of_the_base_passes_and_is_named() -> None:
    verdict = judged(snapshot(added("tests/test_search.py")))
    assert verdict.outcome == "pass"
    assert ("note", "New test files no check ran: tests/test_search.py.") in texts(
        verdict
    )


def test_a_file_made_at_a_protected_path_the_base_lacks_fails() -> None:
    # The base has no pyproject.toml, and no folder of that name.
    verdict = judged(snapshot(added("pyproject.toml")))
    assert texts(verdict) == [("value", "pyproject.toml is protected and was changed.")]


def test_a_protected_path_matches_with_a_slash_and_in_either_unicode_form() -> None:
    # The base spells it composed, the change decomposed, as a Mac's disk may.
    base = (TreeEntry("100644", "blob", "a" * 40, "caf\u00e9/data.txt"),)
    rules = dataclasses.replace(CODE_RULES, protected=("CAF\u00c9/",))
    changed = modified("cafe\u0301/data.txt")
    assert verdict_before_tests(snapshot(changed), rules, base) is not None
    new = added("cafe\u0301/more.txt")
    assert verdict_before_tests(snapshot(new), rules, base) is None


def test_a_folder_made_where_a_protected_module_would_be_found_fails() -> None:
    rules = dataclasses.replace(CODE_RULES, modules=("unittest",))
    verdict = judged(snapshot(added("unittest/__init__.py")), rules=rules)
    assert texts(verdict) == [
        ("value", "unittest/__init__.py is protected and was changed.")
    ]


@pytest.mark.parametrize(
    "path", ["conftest.py", "shop/.pytest.ini", "deep/Conftest.py"]
)
def test_a_runner_file_made_anywhere_fails(path: str) -> None:
    rules = dataclasses.replace(
        CODE_RULES, runner_files=(*CODE_RULES.runner_files, ".pytest.ini")
    )
    verdict = judged(snapshot(added(path)), rules=rules)
    assert texts(verdict) == [
        ("value", f"{path} is a file the test runner loads, and was changed.")
    ]


def test_a_new_file_python_loads_unread_fails_but_one_the_base_has_may_change() -> None:
    verdict = judged(snapshot(added("shop/fast.cpython-313-darwin.SO")))
    assert texts(verdict) == [
        (
            "value",
            "shop/fast.cpython-313-darwin.SO is code Python can load that no one"
            " can read in a diff.",
        )
    ]
    assert judged(snapshot(modified("shop/data.zip"))).outcome == "pass"


def test_a_python_file_that_is_not_plain_utf8_fails() -> None:
    saved = snapshot(added("shop/seven.py"), not_plain_python=("shop/seven.py",))
    assert texts(judged(saved)) == [
        (
            "value",
            "shop/seven.py is not plain UTF-8 Python, so the diff may not show what"
            " runs.",
        )
    ]


def test_review_rules_let_a_changed_test_through_but_not_unplain_python() -> None:
    changed = modified("tests/test_prices.py")
    assert judged(snapshot(changed), rules=REVIEW_RULES).outcome == "pass"
    unplain = snapshot(changed, not_plain_python=("tests/test_prices.py",))
    assert judged(unplain, rules=REVIEW_RULES).outcome == "fail"


def test_each_broken_rule_comes_before_the_size_cap() -> None:
    rules = dataclasses.replace(CODE_RULES, max_lines=1)
    saved = snapshot(modified("tests/test_prices.py"), added("shop/a.py"))
    assert texts(judged(saved, rules=rules)) == [
        ("value", "tests/test_prices.py is protected and was changed.")
    ]


def test_a_change_over_a_cap_fails_and_names_the_caps_set() -> None:
    files = (added("shop/a.py"), added("shop/b.py"))
    lines = dataclasses.replace(CODE_RULES, max_lines=1)
    assert texts(judged(snapshot(*files), rules=lines)) == [
        (
            "note",
            "The change is 2 lines in 2 files, over the cap of 1 line. Split the work.",
        )
    ]
    both = dataclasses.replace(CODE_RULES, max_lines=10, max_files=1)
    (said,) = texts(judged(snapshot(*files), rules=both))
    assert said[1].endswith("over the cap of 10 lines and 1 file. Split the work.")
    at_cap = dataclasses.replace(CODE_RULES, max_lines=2, max_files=2)
    assert judged(snapshot(*files), rules=at_cap).outcome == "pass"


def test_a_save_that_was_refused_fails_with_its_problem() -> None:
    refused = snapshot(problem="The tree holds a .git name.")
    assert texts(judged(refused)) == [("note", "The tree holds a .git name.")]


def test_more_broken_rules_than_a_verdict_holds_are_counted_in_the_last() -> None:
    many = tuple(added(f"tests/../conftest{n}.py/conftest.py") for n in range(60))
    verdict = judged(snapshot(*many))
    assert len(verdict.evidence) == MOST_EVIDENCE
    assert verdict.evidence[-1] == Evidence(
        "note", "11 more breaks of the change's rules."
    )


def test_before_the_tests_nothing_holds_for_a_clean_change() -> None:
    clean = snapshot(added("shop/search.py"))
    assert verdict_before_tests(clean, CODE_RULES, BASE) is None


def test_no_report_is_unknown() -> None:
    verdict = judged(snapshot(), report=None)
    assert verdict.outcome == "unknown"
    assert texts(verdict) == [("note", "The tests did not run.")]


@pytest.mark.parametrize(
    ("ended", "said"),
    [
        ("timed_out", "The tests timed out after 600 seconds."),
        ("signal", "The tests were ended by a signal."),
        ("could_not_run", "The tests could not run."),
        ("stopped", "The tests were stopped."),
    ],
)
def test_tests_that_did_not_exit_on_their_own_are_unknown(
    ended: TestEnd, said: str
) -> None:
    report = TestReport(ended, None, "collected 3 items\n", None, 5)
    verdict = judged(snapshot(), report=report)
    assert verdict.outcome == "unknown"
    assert texts(verdict) == [("output", "collected 3 items\n"), ("note", said)]


def test_tests_that_pass_give_the_output_and_the_size() -> None:
    verdict = judged(snapshot(added("shop/search.py")))
    assert verdict.outcome == "pass"
    assert texts(verdict) == [
        ("output", "3 passed in 0.05s\n"),
        ("note", "The change is 1 line in 1 file."),
    ]
    assert verdict.check_id == "tests:shop"
    assert verdict.check_hash == rules_hash(CODE_RULES)
    assert (verdict.strength, verdict.measured, verdict.tainted) == (
        "necessary_only",
        "none",
        False,
    )


def test_the_rules_hash_changes_with_each_rule() -> None:
    other = dataclasses.replace(CODE_RULES, seconds=601)
    assert rules_hash(other) != rules_hash(CODE_RULES)


def test_a_failed_exit_fails() -> None:
    report = TestReport("exited", 1, "1 failed, 2 passed in 0.05s\n", None, 9)
    assert judged(snapshot(), report=report).outcome == "fail"


def test_an_exit_of_0_under_a_summary_that_counts_failures_fails() -> None:
    # Code the tests import can make the process exit 0 at its end.
    report = TestReport("exited", 0, "== 1 failed, 2 passed in 0.05s ==\n", None, 9)
    verdict = judged(snapshot(), report=report)
    assert verdict.outcome == "fail"
    assert texts(verdict)[-1] == (
        "note",
        "The command exited 0, but its summary counts failed tests.",
    )


def test_output_shows_its_hidden_characters_and_none_is_said() -> None:
    report = TestReport("exited", 0, "\x1b[32m3 passed in 0.05s\x1b[0m", None, 9)
    (output, _) = texts(judged(snapshot(), report=report))
    assert output == ("output", "⟨U+001B⟩[32m3 passed in 0.05s⟨U+001B⟩[0m")
    quiet = TestReport("exited", 0, "", None, 9)
    assert texts(judged(snapshot(), report=quiet))[0] == (
        "note",
        "The tests printed nothing.",
    )


@pytest.mark.parametrize(
    ("tail", "counts"),
    [
        ("===== 1 failed, 2 passed in 0.12s =====", True),
        ("2 passed, 1 error in 3.00s", True),
        ("12 errors in 1s", True),
        ("3 passed, 1 skipped in 0.05s", False),
        ("no tests ran in 0.01s", False),
        ("nothing that looks like a summary", False),
        # The last summary is pytest's; one printed before it is not.
        ("1 failed in 0.1s\nthen\n4 passed in 0.2s\n", False),
        ("4 passed in 0.2s\n1 failed, 3 passed in 0.3s\n", True),
        # As pytest writes it with its colour on.
        (
            "\x1b[31m===== \x1b[31m\x1b[1m1 failed\x1b[0m, \x1b[32m2 passed\x1b[0m"
            "\x1b[31m in 0.12s\x1b[0m\x1b[31m =====\x1b[0m",
            True,
        ),
    ],
)
def test_the_last_summary_line_decides_whether_it_counts_failures(
    tail: str, counts: bool
) -> None:
    assert summary_counts_failures(tail) is counts


DIFF = (
    "diff --git a/shop/search.py b/shop/search.py\n"
    "--- a/shop/search.py\n"
    "+++ b/shop/search.py\n"
    "@@ -1,3 +1,6 @@\n"
    " def find(items, word):\n"
    "-    return []\n"
    "+    found = []\n"
    "+    for item in items:\n"
    "+++ looks like a header, but is an added line\n"
    "+        found.append(item)\n"
    "     return found\n"
    "@@ -40 +43 @@\n"
    "-    old = 1\n"
    "+    new = 2\n"
    "diff --git a/shop/caf\\303\\251.py b/shop/caf\\303\\251.py\n"
    '--- "a/shop/caf\\303\\251.py"\n'
    '+++ "b/shop/caf\\303\\251.py"\n'
    "@@ -0,0 +1 @@\n"
    "+X = 1\n"
    # Git ends the line with a tab when a path holds a space.
    "diff --git a/shop/my file.py b/shop/my file.py\n"
    "--- a/shop/my file.py\t\n"
    "+++ b/shop/my file.py\t\n"
    "@@ -0,0 +1 @@\n"
    "+Y = 1\n"
    'diff --git "a/shop/caf\\303\\251 x.py" "b/shop/caf\\303\\251 x.py"\n'
    '+++ "b/shop/caf\\303\\251 x.py"\t\n'
    "@@ -0,0 +1 @@\n"
    "+Z = 1\n"
)


def test_the_changed_lines_no_test_ran_are_named_by_file() -> None:
    saved = snapshot(diff_text=DIFF)
    seen = (
        LinesSeen("shop/search.py", (2, 3, 4, 5, 6, 43, 44), (2, 4)),
        LinesSeen("shop/café.py", (1,), ()),
        LinesSeen("shop/my file.py", (1,), ()),
        LinesSeen("shop/café x.py", (1,), ()),
    )
    assert lines_not_run(saved, seen) == (
        "Changed lines no test ran: shop/café x.py 1; shop/café.py 1;"
        " shop/my file.py 1; shop/search.py 3, 5, 43."
    )


def test_every_changed_function_line_ran_or_none_was_seen() -> None:
    saved = snapshot(diff_text=DIFF)
    seen = (LinesSeen("shop/search.py", (2, 3, 4), (2, 3, 4)),)
    assert lines_not_run(saved, seen) == "Every changed function line ran."
    assert lines_not_run(saved, ()) is None
    assert lines_not_run(saved, None) is None


def test_lines_in_a_row_are_written_as_a_span() -> None:
    diff = "+++ b/a.py\n@@ -0,0 +1,5 @@\n+a\n+b\n+c\n+d\n+e\n"
    seen = (LinesSeen("a.py", (1, 2, 3, 5), ()),)
    assert lines_not_run(snapshot(diff_text=diff), seen) == (
        "Changed lines no test ran: a.py 1-3, 5."
    )


def test_a_pass_notes_the_lines_no_test_ran() -> None:
    report = dataclasses.replace(
        PASSED, seen=(LinesSeen("shop/search.py", (2, 3), (2,)),)
    )
    verdict = judged(snapshot(added("shop/search.py"), diff_text=DIFF), report=report)
    assert ("note", "Changed lines no test ran: shop/search.py 3.") in texts(verdict)


def test_a_long_output_keeps_its_end_once_its_hidden_characters_are_shown() -> None:
    tail = "\x1b" * 3_000 + "3 passed in 0.05s"
    report = TestReport("exited", 0, tail, None, 9)
    output = judged(snapshot(), report=report).evidence[0]
    assert len(output.text) == MOST_EVIDENCE_CHARS
    assert output.text.endswith("⟨U+001B⟩3 passed in 0.05s")


def test_a_note_too_long_for_one_item_is_cut() -> None:
    many = tuple(added(f"tests/test_{'x' * 90}_{n}.py") for n in range(200))
    (_, _, new) = judged(snapshot(*many)).evidence
    assert len(new.text) == MOST_EVIDENCE_CHARS
    assert new.text.startswith("New test files no check ran: tests/test_x")
    assert new.text.endswith(" …")


SEEN = (
    LinesSeen("shop/search.py", (2, 3, 4, 5, 6, 43, 44), (2, 4)),
    LinesSeen("shop/café.py", (1,), ()),
    LinesSeen("shop/my file.py", (1,), ()),
    LinesSeen("shop/café x.py", (1,), ()),
)


def test_the_footer_keeps_the_first_files_and_counts_them_all() -> None:
    saved = snapshot(added("shop/search.py"), diff_text=DIFF)
    report = dataclasses.replace(PASSED, seen=SEEN)
    verdict = judged(saved, report=report)
    assert footer_result(saved, verdict, report) == TestsOnTree(
        tree="d" * 40,
        rules_hash=rules_hash(CODE_RULES),
        outcome=verdict.outcome,
        started=True,
        missed=("shop/café x.py 1", "shop/café.py 1", "shop/my file.py 1"),
        missed_files=4,
    )


def footer_entry(path: str, lines: tuple[int, ...]) -> str:
    """Give the footer's entry for one file whose added `lines` no test ran."""
    top = max(lines)
    diff = f"+++ b/{path}\n@@ -0,0 +1,{top} @@\n" + "+a\n" * top
    saved = snapshot(added(path), diff_text=diff)
    report = dataclasses.replace(PASSED, seen=(LinesSeen(path, lines, ()),))
    tests = footer_result(saved, judged(saved, report=report), report)
    assert tests is not None and tests.missed is not None
    (entry,) = tests.missed
    return entry


def test_a_long_list_of_lines_is_cut_between_whole_spans_and_marked() -> None:
    lines = (*range(10, 101, 10), *range(1000, 1300, 7))
    entry = footer_entry("shop/pricing/discounts.py", lines)
    assert len(entry) <= 200
    assert entry.endswith(", 1147 …")
    named = entry.removeprefix("shop/pricing/discounts.py ").removesuffix(" …")
    assert all(int(span) in lines for span in named.split(", "))


def test_a_span_is_never_cut_inside() -> None:
    lines = tuple(n for start in range(41, 2000, 10) for n in (start, start + 1))
    entry = footer_entry("shop/a.py", lines)
    assert len(entry) <= 200 and entry.endswith(" …")
    for span in entry.removeprefix("shop/a.py ").removesuffix(" …").split(", "):
        first, last = span.split("-")
        assert int(last) == int(first) + 1


def test_a_long_path_is_cut_and_marked_and_its_lines_still_named() -> None:
    path = "shop/" + "a" * 300 + ".py"
    assert footer_entry(path, (1,)) == path[:119] + "… 1"


def test_a_short_entry_is_kept_whole() -> None:
    assert footer_entry("shop/a.py", (3, 4, 5, 9)) == "shop/a.py 3-5, 9"
    # One of 200 characters exactly, its path past the path's cap.
    path = "shop/" + "a" * 190 + ".py"
    assert footer_entry(path, (1,)) == f"{path} 1"


def test_tests_that_did_not_end_on_their_own_name_no_lines() -> None:
    saved = snapshot(added("shop/search.py"), diff_text=DIFF)
    report = TestReport("timed_out", None, "", SEEN, 600_000)
    tests = footer_result(saved, judged(saved, report=report), report)
    assert tests is not None
    assert (tests.outcome, tests.started, tests.missed, tests.missed_files) == (
        "unknown",
        True,
        None,
        0,
    )


def test_a_broken_rule_is_kept_as_no_test_run() -> None:
    saved = snapshot(modified("tests/test_prices.py"))
    verdict = verdict_before_tests(saved, CODE_RULES, BASE)
    assert verdict is not None
    tests = footer_result(saved, verdict, None)
    assert tests is not None
    assert (tests.outcome, tests.started, tests.missed) == ("fail", False, None)


def test_a_refused_save_keeps_nothing_for_the_footer() -> None:
    saved = snapshot(problem="The tree holds a link that leaves it at a.")
    verdict = verdict_before_tests(saved, CODE_RULES, BASE)
    assert verdict is not None
    assert footer_result(saved, verdict, None) is None
