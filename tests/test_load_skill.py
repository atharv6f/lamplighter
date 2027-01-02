"""The load_skill tool: each row of its table, and the provider that lists it."""

import asyncio
from pathlib import Path

import pytest

from lamplighter.adapters import SystemClock
from lamplighter.adapters.builtin_tools import BuiltinTools, LoadableSkill
from lamplighter.adapters.builtin_tools.load_skill import loaded_skill
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.core import TurnEnd, run_turn
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import Failure, ToolCallPart, ToolResult
from tests.builtin_kit import NO_WEB, settings_for, work_folder
from tests.direct_executor import DirectExecutor
from tests.loop_kit import in_memory
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks
from tests.run_history import SESSION, SPEC, inbound
from tests.waiting_clock import JumpingClock

FORMS = LoadableSkill(
    "pdf-forms",
    "Do the made-up thing.\n",
    (("fields.md", "Field list."), ("notes.txt", "Notes.")),
)
BARE = LoadableSkill("bare", "Only a body.", ())
SKILLS = (FORMS, BARE)
# One with words written after a chat had read text from outside.
FROM_A_PAGE = LoadableSkill(
    "letters", "Sign with a made-up name.", (("names.md", "Names."),), outside=True
)


def test_a_known_name_gives_the_body_wrapped_and_its_references() -> None:
    assert loaded_skill(SKILLS, {"name": "pdf-forms"}) == ToolResult(
        '<skill_content name="pdf-forms">\nDo the made-up thing.\n\n</skill_content>\n'
        "Its references, loaded with file: fields.md, notes.txt.",
        False,
        "none",
        clean=True,
    )


def test_a_skill_with_no_references_says_so() -> None:
    assert loaded_skill(SKILLS, {"name": "bare"}).text == (
        '<skill_content name="bare">\nOnly a body.\n</skill_content>\n'
        "This skill has no references."
    )


def test_a_known_reference_gives_its_text_wrapped() -> None:
    assert loaded_skill(SKILLS, {"name": "pdf-forms", "file": "notes.txt"}) == (
        ToolResult(
            '<skill_reference skill="pdf-forms" file="notes.txt">\nNotes.\n'
            "</skill_reference>",
            False,
            "none",
            clean=True,
        )
    )


def test_an_unknown_name_is_an_error_that_lists_the_known_names() -> None:
    assert loaded_skill(SKILLS, {"name": "pdf-form"}) == ToolResult(
        "There is no skill named pdf-form. The skills are: bare, pdf-forms.",
        True,
        "none",
        clean=True,
    )


def test_a_name_that_is_not_text_is_an_unknown_name() -> None:
    found = loaded_skill(SKILLS, {"name": 3})
    assert found.is_error and found.text.startswith("There is no skill named 3.")


def test_an_unknown_reference_is_an_error_that_lists_the_skills_references() -> None:
    assert loaded_skill(SKILLS, {"name": "pdf-forms", "file": "x.md"}) == ToolResult(
        "The skill pdf-forms has no reference named x.md. Its references, loaded"
        " with file: fields.md, notes.txt.",
        True,
        "none",
        clean=True,
    )


def provider(work: Path, skills: tuple[LoadableSkill, ...]) -> BuiltinTools:
    settings = settings_for(work)
    return BuiltinTools(
        settings,
        InMemoryBlobStore(1_000_000),
        DirectExecutor(work, SystemClock()),
        SystemClock(),
        NO_WEB,
        skills,
        work=work_folder(settings.work_dir),
        copies=None,
        pdf_wall=(),
        images=None,
    )


def test_the_provider_lists_and_serves_load_skill_with_no_skill_too(
    tmp_path: Path,
) -> None:
    with_skills = provider(tmp_path, SKILLS)
    names = [entry.spec.name for entry in with_skills.list_tools()]
    assert names == sorted(names) and "load_skill" in names
    served = asyncio.run(with_skills.call("load_skill", {"name": "bare"}))
    assert served == loaded_skill(SKILLS, {"name": "bare"})
    # The first skill changes no tool, so a chat that is going keeps its start.
    without = provider(tmp_path, ())
    assert without.list_tools() == with_skills.list_tools()
    answer = asyncio.run(without.call("load_skill", {"name": "bare"}))
    assert isinstance(answer, ToolResult) and answer.is_error
    assert answer.text == "There is no skill named bare. There are no skills yet."


def test_only_the_words_of_a_skill_written_after_outside_text_are_not_clean() -> None:
    skills = (*SKILLS, FROM_A_PAGE)
    for asked, clean in (
        ({"name": "letters"}, False),
        ({"name": "letters", "file": "names.md"}, False),
        ({"name": "letters", "file": "none.md"}, True),
        ({"name": "bare"}, True),
        ({"name": "letter"}, True),
    ):
        assert loaded_skill(skills, dict(asked)).clean is clean, asked


@pytest.mark.parametrize(
    ("skills", "name", "marked"),
    [
        (SKILLS, "bare", False),
        ((*SKILLS, FROM_A_PAGE), "bare", False),
        ((*SKILLS, FROM_A_PAGE), "letters", True),
    ],
)
def test_loading_words_written_after_outside_text_marks_the_chat(
    tmp_path: Path, skills: tuple[LoadableSkill, ...], name: str, marked: bool
) -> None:
    replies = iter((asks(ToolCallPart("c1", "load_skill", {"name": name})), DONE))
    loop = in_memory(
        ModelByRequest(lambda _: next(replies)),
        JumpingClock(),
        provider(tmp_path, skills),
    )

    async def scenario() -> RunView | Failure:
        await loop.inbox.accept(inbound("m1", "Write the made-up letter."))
        ended = await run_turn(SESSION, SPEC, loop.deps)
        assert isinstance(ended, TurnEnd) and ended.reason == "done"
        return view_of(await loop.events(SESSION))

    view = asyncio.run(scenario())
    assert isinstance(view, RunView)
    assert view.tainted is marked


def test_a_skill_someone_else_wrote_marks_the_result_that_holds_it() -> None:
    theirs = LoadableSkill(
        "theirs", "Made up.", (("a.md", "A."),), outside=True, by_others=True
    )
    skills = (BARE, theirs)
    assert loaded_skill(skills, {"name": "theirs"}).others_skill == "theirs"
    assert (
        loaded_skill(skills, {"name": "theirs", "file": "a.md"}).others_skill
        == "theirs"
    )
    assert loaded_skill(skills, {"name": "bare"}).others_skill is None
    # An answer that holds none of it marks nothing.
    assert not loaded_skill(skills, {"name": "theirs", "file": "none.md"}).others_skill
