"""The system texts of the front: their order, those left out, the index."""

import pytest

from lamplighter.core import (
    FIXED_TEXTS,
    Front,
    SkillEntry,
    front_texts,
    session_front,
    skills_index,
)
from lamplighter.core.harness_texts import (
    ABOUT_LAMPLIGHTER,
    AFTER_ANOTHER_MODEL,
    AUTHORITY_ORDER,
    LOAD_SKILL_LINE,
    MODEL_AT_A_PROVIDER,
    MODEL_ON_THIS_MAC,
)
from lamplighter.core.prompt_front import with_skills
from lamplighter.ports import Event

SYSTEM = "You are a made-up helper."
SKILLS = (SkillEntry("zeta", "Made-up last."), SkillEntry("alpha", "Made-up first."))


def test_the_five_texts_are_in_their_order() -> None:
    texts = front_texts(SYSTEM, "Answer in metric units.", SKILLS)
    assert texts == (
        SYSTEM,
        AUTHORITY_ORDER,
        "<standing_instructions>\nAnswer in metric units.\n</standing_instructions>",
        skills_index(SKILLS),
        ABOUT_LAMPLIGHTER,
    )


@pytest.mark.parametrize("instructions", [None, "", " \n\t\r\n"])
def test_instructions_that_are_empty_are_left_out(instructions: str | None) -> None:
    assert front_texts(SYSTEM, instructions, SKILLS) == (
        SYSTEM,
        AUTHORITY_ORDER,
        skills_index(SKILLS),
        ABOUT_LAMPLIGHTER,
    )


def test_an_empty_index_is_there_when_there_is_no_skill() -> None:
    assert front_texts(SYSTEM, None, ()) == (
        SYSTEM,
        AUTHORITY_ORDER,
        f"<available_skills>\n</available_skills>\n{LOAD_SKILL_LINE}",
        ABOUT_LAMPLIGHTER,
    )


def test_a_chats_own_list_of_skills_takes_the_place_of_the_runs() -> None:
    begun = front_texts(SYSTEM, "A.", ())
    assert with_skills(front_texts(SYSTEM, "A.", SKILLS), ()) == begun
    assert with_skills(begun, SKILLS) == front_texts(SYSTEM, "A.", SKILLS)


def test_a_sessions_memory_index_comes_last_after_the_facts() -> None:
    front = Front((), front_texts(SYSTEM, "A.", SKILLS))
    snapshot = Event(
        session_id="s",
        seq=1,
        pos=1,
        event_id="e1",
        type="memory_snapshot",
        v=1,
        payload={"text": "<memory>made up</memory>"},
        at="2026-01-01T00:00:00.000000Z",
        run_id="r",
        step=None,
        duration_ms=None,
        cause=None,
    )
    texts = session_front(front, [snapshot]).system
    assert texts[-2:] == (ABOUT_LAMPLIGHTER, "<memory>made up</memory>")


def test_every_text_the_code_puts_in_the_front_is_one_of_the_fixed_texts() -> None:
    # The config id hashes the fixed texts, so a text the code adds to the
    # front and not to them would change under a run open across an upgrade.
    yours = (
        SYSTEM,
        "<standing_instructions>\nA.\n</standing_instructions>",
    )
    for text in front_texts(SYSTEM, "A.", SKILLS):
        if text in yours:
            continue
        if text == skills_index(SKILLS):
            assert text.endswith(LOAD_SKILL_LINE)
            assert LOAD_SKILL_LINE in FIXED_TEXTS
            continue
        assert text in FIXED_TEXTS
    assert set(FIXED_TEXTS) == {
        AUTHORITY_ORDER,
        LOAD_SKILL_LINE,
        ABOUT_LAMPLIGHTER,
        MODEL_ON_THIS_MAC,
        MODEL_AT_A_PROVIDER,
        AFTER_ANOTHER_MODEL,
    }


def test_instructions_are_put_in_as_they_are() -> None:
    text = "  <b>keep</b> & this\r\n"
    (_, _, wrapped, _, _) = front_texts(SYSTEM, text, ())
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
