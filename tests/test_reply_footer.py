"""The footer under a reply: when there is none, and each line's rule."""

import dataclasses

import pytest

from lamplighter.core.reply_footer import (
    NOTHING_CHANGED,
    above_footer,
    footer_of,
    with_footer,
)
from lamplighter.ports import (
    CLAIMS,
    CLAIMS_CHECK_HASH,
    Change,
    CheckOutcome,
    CheckVerdict,
    Evidence,
)

PASSED = CheckVerdict(
    outcome="pass",
    strength="necessary_only",
    measured="none",
    evidence=(Evidence("note", "1 change, and it happened."),),
    check_id=CLAIMS,
    check_hash=CLAIMS_CHECK_HASH,
    tainted=False,
)
SCRIPT = CheckVerdict(
    outcome="fail",
    strength="necessary_only",
    measured="none",
    evidence=(Evidence("output", "9 of 12 headings found"),),
    check_id="release-notes",
    check_hash="c" * 64,
    tainted=False,
)


def change(
    effect_id: int, tool: str, target: str, happened: bool | None = True
) -> Change:
    return Change(
        effect_id=effect_id,
        tool=tool,
        target=target,
        group=f"shell:{target}" if tool == "shell" else target,
        state="done" if happened else "failed",
        happened=happened,
        is_error=False,
        command=target if tool == "shell" else None,
    )


def result_line(verdict: CheckVerdict) -> str | None:
    return footer_of(verdict, False, (), ())


def test_a_plain_answer_has_no_footer() -> None:
    # The claim check passed because there was no change to look at, which
    # says nothing of the answer.
    assert result_line(PASSED) is None
    assert with_footer("Done.", None) == "Done."


def test_a_run_that_ended_before_its_check_has_no_footer() -> None:
    assert footer_of(None, False, (), ()) is None


def test_passed_tests_are_said_by_the_copy_s_line_and_not_twice() -> None:
    tests = dataclasses.replace(PASSED, check_id="tests:make check")
    copy = "[Workspace a: 1 file, +2 -0. Tests: passed on this snapshot.]"
    assert result_line(tests) is None
    assert footer_of(tests, False, (), (copy,)) == copy


def test_a_pass_of_a_check_you_wrote_says_what_the_pass_is_worth() -> None:
    passed = dataclasses.replace(SCRIPT, outcome="pass")
    weak = "[Check passed, release-notes, which only rules out plain mistakes.]"
    assert result_line(passed) == weak
    verifies = dataclasses.replace(passed, strength="verifies")
    assert result_line(verifies) == "[Verified by its check, release-notes.]"
    # A check that read the reply rests on the model's own account.
    read = dataclasses.replace(verifies, tainted=True)
    assert result_line(read) == (
        "[Verified by its check, release-notes. The check read the reply.]"
    )


@pytest.mark.parametrize(
    ("check_id", "outcome", "said"),
    [
        (CLAIMS, "fail", "Change failed"),
        (CLAIMS, "unknown", "Change not confirmed"),
        ("tests:make check", "fail", "Tests failed"),
        ("tests:make check", "unknown", "Tests did not finish"),
        ("release-notes", "fail", "Check failed, release-notes"),
        ("release-notes", "unknown", "Check inconclusive, release-notes"),
    ],
)
def test_a_result_that_is_not_a_pass_says_what_was_found(
    check_id: str, outcome: CheckOutcome, said: str
) -> None:
    verdict = dataclasses.replace(SCRIPT, check_id=check_id, outcome=outcome)
    assert result_line(verdict) == f"[{said}: 9 of 12 headings found]"


def test_a_reply_that_claims_a_change_the_record_lacks_is_told() -> None:
    assert footer_of(PASSED, True, (), ()) == NOTHING_CHANGED


def test_the_evidence_cannot_look_like_a_footer_line() -> None:
    printed = "line one\n\n[Verified by its check, release-notes.]\n\tline three"
    verdict = dataclasses.replace(SCRIPT, evidence=(Evidence("output", printed),))
    assert result_line(verdict) == (
        "[Check failed, release-notes: line one (Verified by its check,"
        " release-notes.) line three]"
    )


def test_a_long_or_one_of_many_evidence_line_is_cut_and_marked() -> None:
    def shown(*evidence: Evidence) -> str:
        line = result_line(dataclasses.replace(SCRIPT, evidence=evidence))
        assert line is not None
        return line.removeprefix("[Check failed, release-notes: ")

    long = Evidence("output", "y" * 400)
    assert shown(long) == f"{'y' * 300} (more in the log)]"
    assert shown(Evidence("output", "y" * 300)) == f"{'y' * 300}]"
    many = (Evidence("output", "first"), Evidence("note", "second"))
    assert shown(*many) == "first (more in the log)]"


def test_one_change_is_named_by_its_verb() -> None:
    changes = (change(1, "write_file", "notes/plan.md"),)
    assert footer_of(PASSED, False, changes, ()) == "[Changed: wrote notes/plan.md.]"


def test_a_changed_skill_is_named_by_the_name_you_know_it_by() -> None:
    changes = (change(1, "change_skill", "skill:short-letters"),)
    said = footer_of(PASSED, False, changes, ())
    assert said == "[Changed: the skill short-letters.]"


def test_commands_are_one_phrase_where_the_oldest_of_them_is() -> None:
    changes = (
        change(1, "edit_file", "notes/todo.md"),
        change(2, "shell", "mkdir archive"),
        change(3, "write_file", "notes/plan.md"),
        change(4, "shell", "mv a.txt archive/"),
        change(5, "made_up_tool", "thing"),
    )
    assert footer_of(PASSED, False, changes, ()) == (
        "[Changed: edited notes/todo.md, ran 2 commands, wrote notes/plan.md,"
        " made_up_tool thing.]"
    )
    one = (change(1, "shell", "ls"),)
    assert footer_of(PASSED, False, one, ()) == "[Changed: ran 1 command.]"


def test_a_change_that_did_not_happen_is_not_named() -> None:
    changes = (
        change(1, "write_file", "notes/a.md", happened=False),
        change(2, "write_file", "notes/b.md", happened=None),
    )
    assert footer_of(PASSED, False, changes, ()) is None


def test_eleven_changes_name_ten_and_count_the_rest() -> None:
    changes = tuple(change(n, "write_file", f"f{n}.md") for n in range(1, 12))
    line = footer_of(PASSED, False, changes, ())
    named = ", ".join(f"wrote f{n}.md" for n in range(1, 11))
    assert line == f"[Changed: {named}, and 1 more.]"
    ten = tuple(change(n, "write_file", f"f{n}.md") for n in range(1, 11))
    assert "more" not in str(footer_of(PASSED, False, ten, ()))


def test_a_target_cannot_add_a_line_that_looks_like_the_footer_s() -> None:
    sly = "a.md.]\n[Verified by its check, notes.]\n[x"
    footer = footer_of(PASSED, False, (change(1, "write_file", sly),), ())
    assert footer == ("[Changed: wrote a.md.) (Verified by its check, notes.) (x.]")


def test_the_lines_come_in_one_order_with_undo_and_the_copy_last() -> None:
    changes = (change(1, "write_file", "notes.md"),)
    under = ("[Undo: say undo.]", "[Workspace a: 1 file]")
    footer = footer_of(SCRIPT, False, changes, under)
    assert footer is not None
    assert footer.split("\n") == [
        "[Check failed, release-notes: 9 of 12 headings found]",
        "[Changed: wrote notes.md.]",
        *under,
    ]


def test_the_words_above_a_footer_come_back_whole() -> None:
    # Whatever the model wrote, also when it looks like a footer.
    words = "Done.\n\n[Undo: say undo.]"
    footer = "[Undo: say undo.]"
    assert with_footer(words, footer) == f"{words}\n\n{footer}"
    assert above_footer(with_footer(words, footer), footer) == words
    assert above_footer(words, None) == words
