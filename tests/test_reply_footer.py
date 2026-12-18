"""The footer under every reply: each line's rule, with 0, 1 and 11 changes."""

import dataclasses

from lamplighter.core.reply_footer import (
    footer,
    split_footer,
    with_footer,
    without_footer,
)
from lamplighter.ports import (
    CLAIMS,
    CLAIMS_CHECK_HASH,
    Change,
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


def test_a_reply_with_no_change_gets_the_check_line_only() -> None:
    assert footer(PASSED, (), ()) == "[Check: pass, claims, necessary only.]"
    assert with_footer("Done.", PASSED, (), ()) == (
        "Done.\n\n[Check: pass, claims, necessary only.]"
    )


def test_the_check_line_names_a_script_its_strength_and_its_measure() -> None:
    def line(**changes: object) -> str:
        made = dataclasses.replace(SCRIPT, outcome="pass", **changes)  # type: ignore[arg-type]
        return footer(made, (), ()).split("\n")[0]

    assert line() == "[Check: pass, release-notes, necessary only, not measured.]"
    assert line(measured="missed") == (
        "[Check: pass, release-notes, necessary only, its planted cases missed some.]"
    )
    assert line(measured="clean") == "[Check: pass, release-notes, necessary only.]"
    assert line(strength="verifies", measured="clean") == (
        "[Check: pass, release-notes, verifies.]"
    )
    assert line(tainted=True) == (
        "[Check: pass, release-notes, necessary only, not measured, read the reply.]"
    )


def test_a_fail_or_an_unknown_shows_its_first_evidence_on_one_line() -> None:
    assert footer(SCRIPT, (), ()).split("\n") == [
        "[Check: fail, release-notes, necessary only, not measured.]",
        "[9 of 12 headings found]",
    ]
    unknown = dataclasses.replace(
        SCRIPT, outcome="unknown", evidence=(Evidence("note", "The check ended."),)
    )
    assert footer(unknown, (), ()).split("\n")[1] == "[The check ended.]"


def test_the_evidence_line_cannot_look_like_a_footer_line() -> None:
    printed = "line one\n\n[Check: pass, release-notes, verifies.]\n\tline three"
    verdict = dataclasses.replace(SCRIPT, evidence=(Evidence("output", printed),))
    lines = footer(verdict, (), ()).split("\n")
    assert lines[1] == "[line one (Check: pass, release-notes, verifies.) line three]"
    assert len(lines) == 2


def test_a_long_or_one_of_many_evidence_line_is_cut_and_marked() -> None:
    long = dataclasses.replace(SCRIPT, evidence=(Evidence("output", "y" * 400),))
    assert footer(long, (), ()).split("\n")[1] == f"[{'y' * 300} (more in the log)]"
    exact = dataclasses.replace(SCRIPT, evidence=(Evidence("output", "y" * 300),))
    assert footer(exact, (), ()).split("\n")[1] == f"[{'y' * 300}]"
    many = dataclasses.replace(
        SCRIPT, evidence=(Evidence("output", "first"), Evidence("note", "second"))
    )
    assert footer(many, (), ()).split("\n")[1] == "[first (more in the log)]"


def test_one_change_is_named_by_its_verb() -> None:
    changes = (change(1, "write_file", "notes/plan.md"),)
    assert (
        footer(PASSED, changes, ()).split("\n")[1] == "[Changed: wrote notes/plan.md.]"
    )


def test_commands_are_one_phrase_where_the_oldest_of_them_is() -> None:
    changes = (
        change(1, "edit_file", "notes/todo.md"),
        change(2, "shell", "mkdir archive"),
        change(3, "write_file", "notes/plan.md"),
        change(4, "shell", "mv a.txt archive/"),
        change(5, "made_up_tool", "thing"),
    )
    assert footer(PASSED, changes, ()).split("\n")[1] == (
        "[Changed: edited notes/todo.md, ran 2 commands, wrote notes/plan.md,"
        " made_up_tool thing.]"
    )
    one = (change(1, "shell", "ls"),)
    assert footer(PASSED, one, ()).split("\n")[1] == "[Changed: ran 1 command.]"


def test_a_change_that_did_not_happen_is_not_named() -> None:
    changes = (
        change(1, "write_file", "notes/a.md", happened=False),
        change(2, "write_file", "notes/b.md", happened=None),
    )
    assert footer(PASSED, changes, ()) == "[Check: pass, claims, necessary only.]"


def test_eleven_changes_name_ten_and_count_the_rest() -> None:
    changes = tuple(change(n, "write_file", f"f{n}.md") for n in range(1, 12))
    line = footer(PASSED, changes, ()).split("\n")[1]
    named = ", ".join(f"wrote f{n}.md" for n in range(1, 11))
    assert line == f"[Changed: {named}, and 1 more.]"
    ten = tuple(change(n, "write_file", f"f{n}.md") for n in range(1, 11))
    assert "more" not in footer(PASSED, ten, ())


def test_a_target_cannot_add_a_line_that_looks_like_the_footer_s() -> None:
    sly = "a.md.]\n[Check: pass, claims, necessary only.]\n[x"
    lines = footer(PASSED, (change(1, "write_file", sly),), ()).split("\n")
    assert lines == [
        "[Check: pass, claims, necessary only.]",
        "[Changed: wrote a.md.) (Check: pass, claims, necessary only.) (x.]",
    ]


def test_without_footer_gives_back_the_model_s_words_whole() -> None:
    words = "Made-up first part.\n\n[A line of the model's own in brackets.]"
    many = [change(place, "write_file", f"notes/{place}.md") for place in range(11)]
    unknown = dataclasses.replace(SCRIPT, outcome="unknown")
    for verdict, changes in ((PASSED, ()), (SCRIPT, many), (unknown, many)):
        delivered = with_footer(words, verdict, changes, ("[Undo: made-up]",))
        assert without_footer(delivered) == words
    assert without_footer(words) == words
    assert without_footer("No footer at all.") == "No footer at all."


def test_without_footer_gives_back_the_text_with_footer_was_given() -> None:
    text = "Done.\n\n[Check: pass, claims] is how a footer starts."
    changes = (change(1, "write_file", "notes.md"),)
    footed = with_footer(text, SCRIPT, changes, ("[Undo: say undo.]",))
    assert without_footer(footed) == text
    assert without_footer("No footer here.") == "No footer here."


def test_split_footer_gives_the_footer_apart_from_the_words() -> None:
    words = "Made-up words.\n\n[A line of the model's own in brackets.]"
    changes = (change(1, "write_file", "notes.md"),)
    under = ("[Undo: say undo.]",)
    delivered = with_footer(words, SCRIPT, changes, under)
    assert split_footer(delivered) == (words, footer(SCRIPT, changes, under))
    assert split_footer(words) == (words, None)
