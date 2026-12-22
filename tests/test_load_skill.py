"""The load_skill tool: each row of its table, and the provider that lists it."""

import asyncio
from pathlib import Path

from lamplighter.adapters import SystemClock
from lamplighter.adapters.builtin_tools import BuiltinTools, LoadableSkill
from lamplighter.adapters.builtin_tools.load_skill import load_skill
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.ports import Failure, ToolResult
from tests.builtin_kit import NO_WEB, settings_for, work_folder
from tests.direct_executor import DirectExecutor

FORMS = LoadableSkill(
    "pdf-forms",
    "Do the made-up thing.\n",
    (("fields.md", "Field list."), ("notes.txt", "Notes.")),
)
BARE = LoadableSkill("bare", "Only a body.", ())
SKILLS = (FORMS, BARE)


def test_a_known_name_gives_the_body_wrapped_and_its_references() -> None:
    assert load_skill(SKILLS, {"name": "pdf-forms"}) == ToolResult(
        '<skill_content name="pdf-forms">\nDo the made-up thing.\n\n</skill_content>\n'
        "Its references, loaded with file: fields.md, notes.txt.",
        False,
        "none",
    )


def test_a_skill_with_no_references_says_so() -> None:
    assert load_skill(SKILLS, {"name": "bare"}).text == (
        '<skill_content name="bare">\nOnly a body.\n</skill_content>\n'
        "This skill has no references."
    )


def test_a_known_reference_gives_its_text_wrapped() -> None:
    assert load_skill(SKILLS, {"name": "pdf-forms", "file": "notes.txt"}) == (
        ToolResult(
            '<skill_reference skill="pdf-forms" file="notes.txt">\nNotes.\n'
            "</skill_reference>",
            False,
            "none",
        )
    )


def test_an_unknown_name_is_an_error_that_lists_the_known_names() -> None:
    assert load_skill(SKILLS, {"name": "pdf-form"}) == ToolResult(
        "There is no skill named pdf-form. The skills are: bare, pdf-forms.",
        True,
        "none",
    )


def test_a_name_that_is_not_text_is_an_unknown_name() -> None:
    found = load_skill(SKILLS, {"name": 3})
    assert found.is_error and found.text.startswith("There is no skill named 3.")


def test_an_unknown_reference_is_an_error_that_lists_the_skills_references() -> None:
    assert load_skill(SKILLS, {"name": "pdf-forms", "file": "x.md"}) == ToolResult(
        "The skill pdf-forms has no reference named x.md. Its references, loaded"
        " with file: fields.md, notes.txt.",
        True,
        "none",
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
        images=None,
    )


def test_the_provider_lists_and_serves_load_skill_only_with_a_skill(
    tmp_path: Path,
) -> None:
    with_skills = provider(tmp_path, SKILLS)
    names = [entry.spec.name for entry in with_skills.list_tools()]
    assert names == sorted(names) and "load_skill" in names
    served = asyncio.run(with_skills.call("load_skill", {"name": "bare"}))
    assert served == load_skill(SKILLS, {"name": "bare"})
    without = provider(tmp_path, ())
    assert "load_skill" not in [entry.spec.name for entry in without.list_tools()]
    refused = asyncio.run(without.call("load_skill", {"name": "bare"}))
    assert isinstance(refused, Failure) and refused.kind == "invalid_input"
