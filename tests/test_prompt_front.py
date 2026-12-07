"""The system texts of the front: their order, those left out, the index."""

import dataclasses
import re

import pytest

from lamplighter.adapters.job_proposal import PROPOSE_JOB
from lamplighter.app.skill_proposal import PROPOSE_SKILL
from lamplighter.core import (
    FIXED_TEXTS,
    Front,
    SkillEntry,
    front_texts,
    session_front,
    skills_index,
    told_what_it_lacks,
)
from lamplighter.core.connector_grant import LOAD_TOOLS, GrantedSet
from lamplighter.core.harness_texts import (
    ABOUT_LAMPLIGHTER,
    AUTHORITY_ORDER,
    LOAD_SKILL_LINE,
    TOOLS_THE_FACTS_NAME,
    not_in_this_session,
)
from lamplighter.core.memory_tools import MEMORY_TOOL_NAMES
from lamplighter.core.prompt_front import can_load_a_set
from lamplighter.core.sub_run_kinds import READ_PAGES
from lamplighter.ports import Event, ToolSpec
from tests.run_history import SPEC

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


def test_the_index_is_left_out_when_there_is_no_skill() -> None:
    assert front_texts(SYSTEM, None, ()) == (
        SYSTEM,
        AUTHORITY_ORDER,
        ABOUT_LAMPLIGHTER,
    )


def test_the_facts_come_after_the_instructions_when_there_is_no_skill() -> None:
    texts = front_texts(SYSTEM, "Answer in metric units.", ())
    assert texts[2:] == (
        "<standing_instructions>\nAnswer in metric units.\n</standing_instructions>",
        ABOUT_LAMPLIGHTER,
    )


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
        not_in_this_session(TOOLS_THE_FACTS_NAME),
    }


def test_instructions_are_put_in_as_they_are() -> None:
    text = "  <b>keep</b> & this\r\n"
    (_, _, wrapped, _) = front_texts(SYSTEM, text, ())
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


def _tools(*names: str) -> tuple[ToolSpec, ...]:
    return tuple(
        ToolSpec(name, "A made-up tool.", {"type": "object"}) for name in names
    )


def _told(names: tuple[str, ...], can_load: bool = False) -> tuple[str, ...]:
    front = Front(_tools(*names), front_texts(SYSTEM, None, ()))
    return told_what_it_lacks(front, can_load).system


def test_a_front_is_told_which_tools_of_the_facts_it_lacks_after_them() -> None:
    assert _told(("forget", "recall", "remember", "shell")) == (
        SYSTEM,
        AUTHORITY_ORDER,
        ABOUT_LAMPLIGHTER,
        "Not in this session: load_tools, propose_job, propose_skill, read_pages.",
    )


def test_the_line_goes_right_after_the_facts_before_any_later_text() -> None:
    front = Front(_tools(), (SYSTEM, ABOUT_LAMPLIGHTER, "<memory>made up</memory>"))
    told = told_what_it_lacks(front, False)
    assert told.system == (
        SYSTEM,
        ABOUT_LAMPLIGHTER,
        not_in_this_session(TOOLS_THE_FACTS_NAME),
        "<memory>made up</memory>",
    )
    assert told.tools == front.tools


def test_a_front_that_lacks_none_of_the_tools_is_left_as_it_is() -> None:
    texts = _told((*TOOLS_THE_FACTS_NAME, "shell"))
    assert texts == (SYSTEM, AUTHORITY_ORDER, ABOUT_LAMPLIGHTER)


def test_load_tools_counts_as_there_whenever_the_run_can_load_a_set() -> None:
    # It leaves the list once every set is loaded, and the line must not
    # change from one step to the next.
    others = tuple(name for name in TOOLS_THE_FACTS_NAME if name != "load_tools")
    assert _told(others, can_load=True)[-1] == ABOUT_LAMPLIGHTER
    assert _told(others)[-1] == not_in_this_session(("load_tools",))


def test_a_run_can_load_a_set_only_when_one_is_granted_and_not_preloaded() -> None:
    # A job's sets are all loaded from the start, so it never has
    # load_tools and is told so.
    notes = GrantedSet("notes", "Made-up notes.", ("notes__find",))
    files = GrantedSet("files", "Made-up files.", ("files__get",))
    granted = dataclasses.replace(SPEC, connector_sets=(notes, files))
    assert not can_load_a_set(SPEC)
    assert can_load_a_set(granted)
    assert can_load_a_set(dataclasses.replace(granted, preloaded_sets=("notes",)))
    preloaded = dataclasses.replace(granted, preloaded_sets=("files", "notes"))
    assert not can_load_a_set(preloaded)


def test_a_front_with_no_facts_is_told_nothing() -> None:
    # A sub-run's front, with its own kind's text.
    front = Front(_tools(), (SYSTEM, AUTHORITY_ORDER))
    assert told_what_it_lacks(front, False) == front


def test_each_tool_the_facts_name_is_in_the_facts() -> None:
    # A name the facts drop would still be listed as lacked, and a tool the
    # facts add would never be.
    named = set(re.findall(r"\b[a-z]+_[a-z]+\b", ABOUT_LAMPLIGHTER))
    named.remove("about_lamplighter")
    memory = {"remember", "recall", "forget"}
    assert set(TOOLS_THE_FACTS_NAME) == named | memory
    for name in TOOLS_THE_FACTS_NAME:
        assert re.search(rf"\b{name}\b", ABOUT_LAMPLIGHTER)


def test_each_tool_the_facts_name_is_a_tool_of_the_code() -> None:
    # A misspelt name would be listed as lacked in every session.
    code = {PROPOSE_JOB, PROPOSE_SKILL, LOAD_TOOLS, READ_PAGES, *MEMORY_TOOL_NAMES}
    assert set(TOOLS_THE_FACTS_NAME) == code
