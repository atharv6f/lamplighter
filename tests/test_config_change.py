"""A change a model proposes to a stored config: made, or refused by its rules."""

import hashlib
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.app.config_change import Change, apply_change, current_text
from lamplighter.app.config_record import refused_config
from lamplighter.app.skill_header import others_header_lines, skill_file_text
from lamplighter.ports import Failure, JsonObject
from tests.config_kit import SKILL, changed, made_up_record, with_skill

TOOLS = frozenset({"read_file", "shell"})
NEW_SKILL = (
    "---\n"
    "name: check-dates\n"
    "description: Check each made-up date against the calendar.\n"
    "---\n"
    "Look each date up before you write it.\n"
)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.fixture
def parent(tmp_path: Path) -> JsonObject:
    return with_skill(made_up_record(tmp_path))


def skill_change(new_text: str, replaces: str | None = SKILL) -> Change:
    hashed = None if replaces is None else sha256(replaces)
    return Change("skill", "read-first", hashed, new_text)


def refusal(parent: JsonObject, change: Change) -> str:
    found = apply_change(parent, change, TOOLS)
    assert isinstance(found, Failure), "the change was made"
    assert found.kind == "invalid_input"
    return found.message


def made(parent: JsonObject, change: Change) -> dict[str, Any]:
    found = apply_change(parent, change, TOOLS)
    assert not isinstance(found, Failure), found.message
    assert refused_config(found) is None
    return cast(dict[str, Any], found)


def test_a_skill_change_replaces_its_one_file_and_nothing_else(
    parent: JsonObject,
) -> None:
    new_text = SKILL + "Then read it again.\n"
    child = made(parent, skill_change(new_text))
    assert child["skills"]["read-first"] == {"files": {"SKILL.md": new_text}}
    assert {**child, "skills": parent["skills"]} == parent
    # The parent is left as it was.
    assert current_text(parent, "skill", "read-first") == SKILL


def test_a_new_skill_and_a_new_tool_description_are_added(parent: JsonObject) -> None:
    skill = made(parent, Change("skill", "check-dates", None, NEW_SKILL))
    assert skill["skills"]["check-dates"] == {"files": {"SKILL.md": NEW_SKILL}}
    assert "read-first" in skill["skills"]
    text = "Run one made-up command, and read its output whole."
    tool = made(parent, Change("tool_description", "shell", None, text))
    assert tool["tool_descriptions"] == {"shell": text}


def test_a_change_from_another_text_than_the_parents_is_refused(
    parent: JsonObject,
) -> None:
    stale = skill_change(SKILL + "More.\n", replaces=SKILL + "Older.\n")
    assert "another text of skills/read-first/SKILL.md" in refusal(parent, stale)
    as_new = skill_change(SKILL + "More.\n", replaces=None)
    assert "has skills/read-first/SKILL.md already" in refusal(parent, as_new)
    nothing = Change("tool_description", "shell", sha256("Old."), "New.")
    assert "has no tools/shell.md" in refusal(parent, nothing)


def test_a_tool_description_is_replaced_and_the_parent_kept(
    parent: JsonObject,
) -> None:
    # The old text has no last newline, and the new one ends a line.
    old = "Run one made-up command."
    described = changed(parent, "tool_descriptions", to={"shell": old})
    child = made(
        described, Change("tool_description", "shell", sha256(old), old + "\n")
    )
    assert child["tool_descriptions"] == {"shell": old + "\n"}
    assert described["tool_descriptions"] == {"shell": old}


def test_a_change_to_the_same_text_is_refused(parent: JsonObject) -> None:
    message = refusal(parent, skill_change(SKILL))
    assert message == (
        "The change is refused: the new text of skills/read-first/SKILL.md is the"
        " text it has."
    )


def test_forty_lines_may_change_and_forty_one_may_not(parent: JsonObject) -> None:
    forty = SKILL + "".join(f"Step {n}.\n" for n in range(40))
    made(parent, skill_change(forty))
    message = refusal(parent, skill_change(forty + "Step 40.\n"))
    assert message == (
        "The change is refused: the change adds or takes out 41 lines, over the"
        " most of 40."
    )


def test_a_line_that_starts_with_dashes_is_counted(parent: JsonObject) -> None:
    # Taken out, each `---` line shows in the diff as `----`.
    dashes = changed(parent, "tool_descriptions", to={"shell": "---\n" * 41})
    change = Change("tool_description", "shell", sha256("---\n" * 41), "Run it.\n")
    assert "takes out 42 lines" in refusal(dashes, change)


def test_a_line_is_only_ever_cut_at_a_newline(parent: JsonObject) -> None:
    # A line separator is no newline: the text is still one line.
    one_line = "Run it." + "\u2028" * 41
    change = Change("tool_description", "shell", None, one_line)
    assert made(parent, change)["tool_descriptions"] == {"shell": one_line}
    # Each of 21 lines given a Windows line end is one line out and one in.
    longer = SKILL + "".join(f"Step {n}.\n" for n in range(16))
    grown = made(parent, skill_change(longer))
    crlf = Change("skill", "read-first", sha256(longer), longer.replace("\n", "\r\n"))
    assert "takes out 42 lines" in refusal(grown, crlf)


def test_a_skill_over_four_thousand_characters_is_refused(parent: JsonObject) -> None:
    head = NEW_SKILL.replace("Look each date up before you write it.\n", "")
    longest = head + "x" * (4_000 - len(head))
    made(parent, Change("skill", "check-dates", None, longest))
    message = refusal(parent, Change("skill", "check-dates", None, longest + "x"))
    assert "4001 characters, over the most of 4000" in message


def test_a_skill_with_references_is_left_to_you(parent: JsonObject) -> None:
    files = {"SKILL.md": SKILL, "references/dates.md": "Made-up dates."}
    with_reference = changed(parent, "skills", "read-first", "files", to=files)
    message = refusal(with_reference, skill_change(SKILL + "More.\n"))
    assert "has reference files, so only you may change it" in message


def test_a_skill_someone_else_wrote_is_left_to_you(parent: JsonObject) -> None:
    marks = others_header_lines("made-up.example", None)
    theirs = skill_file_text("read-first", "Made up.", "Words.\n", marks)
    held = changed(parent, "skills", "read-first", "files", to={"SKILL.md": theirs})
    message = refusal(held, Change("skill", "read-first", None, theirs + "More.\n"))
    assert "someone else wrote the skill read-first" in message


@pytest.mark.parametrize(
    ("surface", "target", "said"),
    [
        ("skill", "../checks/x", "the skill target: the name '../checks/x'"),
        ("skill", "bench/gate_rule.toml", "the name 'bench/gate_rule.toml'"),
        ("skill", "Read-First", "the name 'Read-First'"),
        ("tool_description", "Read_File", "no tool named 'Read_File'"),
        ("tool_description", "send_money", "no tool named 'send_money'"),
    ],
)
def test_a_target_out_of_reach_is_refused(
    parent: JsonObject, surface: Any, target: str, said: str
) -> None:
    assert said in refusal(parent, Change(surface, target, None, "Made-up text."))


def test_every_rule_of_a_stored_config_holds_for_the_child(parent: JsonObject) -> None:
    long_description = Change("tool_description", "shell", None, "d" * 1_001)
    assert "over the most of 1000" in refusal(parent, long_description)
    other_name = NEW_SKILL.replace("name: check-dates", "name: other-skill")
    named = refusal(parent, Change("skill", "check-dates", None, other_name))
    assert "has the name other-skill in its header" in named
    headless = refusal(parent, Change("skill", "check-dates", None, "Just text.\n"))
    assert "skill check-dates:" in headless
    hidden = refusal(parent, skill_change(SKILL + "Read\u200b it.\n"))
    assert "U+200B" in hidden
