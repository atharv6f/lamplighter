"""One line of a skill changed: what is replaced, and why some are not."""

import pytest

from lamplighter.core.skill_lines import (
    HAS_IT_ALREADY,
    MORE_THAN_ONCE,
    NOT_FOUND,
    NOTHING_LEFT,
    PART_OF_A_LINE,
    SAME_ALREADY,
    NotChanged,
    changed_body,
)

BODY = "# Letters\n\n- Keep it to one page.\n- Sign with a name.\n  - In blue.\n"


@pytest.mark.parametrize(
    ("old", "new", "after"),
    [
        (
            "- Sign with a name.",
            "- Sign with first names.",
            BODY.replace("a name", "first names"),
        ),
        # A line break around the lines, and spaces at an end, don't count.
        (
            "\n- Sign with a name.  \n",
            "- Sign with first names.\n",
            BODY.replace("a name", "first names"),
        ),
        (
            "- Sign with a name.\n  - In blue.",
            "- Don't sign.",
            "# Letters\n\n- Keep it to one page.\n- Don't sign.\n",
        ),
        ("- Keep it to one page.", "", BODY.replace("- Keep it to one page.\n", "")),
        ("", "- Add the date.", BODY + "- Add the date.\n"),
        (" \n", "- Add the date.\n", BODY + "- Add the date.\n"),
    ],
)
def test_only_the_lines_named_are_changed(old: str, new: str, after: str) -> None:
    assert changed_body(BODY, old, new) == after


def test_spaces_nobody_sees_at_the_end_of_a_line_do_not_count() -> None:
    assert changed_body("Do it.  \nAll of it.\n", "Do it.", "Do it twice.") == (
        "Do it twice.\nAll of it.\n"
    )


def test_a_line_added_to_an_empty_skill_is_its_first() -> None:
    assert changed_body("", "", "Say it plainly.") == "Say it plainly.\n"
    assert changed_body("One.\n\n\n", "", "Two.") == "One.\nTwo.\n"


@pytest.mark.parametrize(
    ("body", "old", "new", "why"),
    [
        (BODY, "- Keep it short.", "- Keep it long.", NOT_FOUND),
        # Two lines hold it, so neither is the one meant.
        (BODY, "- ", "* ", NOT_FOUND),
        ("Do it.\nDo it.\n", "Do it.", "Don't.", MORE_THAN_ONCE),
        (BODY, "- Keep it to one page.", "- Keep it to one page.", SAME_ALREADY),
        (BODY, "", "", SAME_ALREADY),
        ("Do it.\n", "Do it.", "", NOTHING_LEFT),
    ],
)
def test_lines_that_cannot_be_changed_say_why(
    body: str, old: str, new: str, why: str
) -> None:
    assert changed_body(body, old, new) == NotChanged(why)


@pytest.mark.parametrize("part", ["one page", "- In blue.", "Keep it to one page."])
def test_a_part_of_a_line_is_refused_with_the_line(part: str) -> None:
    # You are asked about what the call names, so it has to name all of it.
    found = changed_body(BODY, part, "two pages")
    (line,) = [line for line in BODY.split("\n") if part in line]
    assert found == NotChanged(PART_OF_A_LINE.format(line=line), quotes=True)


@pytest.mark.parametrize(
    ("old", "new", "line"),
    [
        # The changed line alone, or the whole skill over again.
        ("", "- Sign with a name.\n- Add the date.", "- Sign with a name."),
        ("", BODY.replace("a name", "initials"), "- Keep it to one page."),
        ("- Keep it to one page.", "- Sign with a name.  ", "- Sign with a name.  "),
        ("", "  - Sign with a name.", "  - Sign with a name."),
    ],
)
def test_a_line_the_skill_has_is_not_put_in_twice(
    old: str, new: str, line: str
) -> None:
    refused = NotChanged(HAS_IT_ALREADY.format(line=line), quotes=True)
    assert changed_body(BODY, old, new) == refused


def test_marks_with_no_words_may_stand_twice() -> None:
    body = "Write it so:\n```\n| a |\n```\n"
    added = "Or so:\n```\n| b |\n```"
    assert changed_body(body, "", added) == f"{body}{added}\n"


def test_lines_given_again_with_one_between_them_are_not_twice() -> None:
    old = "- Keep it to one page.\n- Sign with a name."
    new = "- Keep it to one page.\n- Add the date.\n- Sign with a name."
    assert changed_body(BODY, old, new) == BODY.replace(old, new)
