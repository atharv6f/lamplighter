"""The system texts of the front: their order, those left out, the index."""

import pytest

from lamplighter.core import SkillEntry, front_texts, skills_index
from lamplighter.core.harness_texts import AUTHORITY_ORDER, LOAD_SKILL_LINE

SYSTEM = "You are a made-up helper."
SKILLS = (SkillEntry("zeta", "Made-up last."), SkillEntry("alpha", "Made-up first."))


def test_the_four_texts_are_in_their_order() -> None:
    texts = front_texts(SYSTEM, "Answer in metric units.", SKILLS)
    assert texts == (
        SYSTEM,
        AUTHORITY_ORDER,
        "<standing_instructions>\nAnswer in metric units.\n</standing_instructions>",
        skills_index(SKILLS),
    )


@pytest.mark.parametrize("instructions", [None, "", " \n\t\r\n"])
def test_instructions_that_are_empty_are_left_out(instructions: str | None) -> None:
    assert front_texts(SYSTEM, instructions, SKILLS) == (
        SYSTEM,
        AUTHORITY_ORDER,
        skills_index(SKILLS),
    )


def test_the_index_is_left_out_when_there_is_no_skill() -> None:
    assert front_texts(SYSTEM, None, ()) == (SYSTEM, AUTHORITY_ORDER)


def test_instructions_are_put_in_as_they_are() -> None:
    text = "  <b>keep</b> & this\r\n"
    (_, _, wrapped) = front_texts(SYSTEM, text, ())
    assert wrapped == f"<standing_instructions>\n{text}\n</standing_instructions>"


def test_the_index_lists_each_skill_sorted_by_name_and_says_how_to_load_one() -> None:
    assert skills_index(SKILLS).split("\n") == [
        "<available_skills>",
        "<skill><name>alpha</name><description>Made-up first.</description></skill>",
        "<skill><name>zeta</name><description>Made-up last.</description></skill>",
        "</available_skills>",
        LOAD_SKILL_LINE,
    ]


def test_the_same_input_gives_the_same_texts_whatever_the_order_of_the_skills() -> None:
    once = front_texts(SYSTEM, "A.", SKILLS)
    again = front_texts(SYSTEM, "A.", tuple(reversed(SKILLS)))
    assert once == again
