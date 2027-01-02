"""The `propose_skill` tool: a yes makes a skill that is in use at once."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryConfigStore
from lamplighter.app.config_record import refused_config
from lamplighter.app.skill_changing import CHANGE_SKILL
from lamplighter.app.skill_header import SkillFile, read_skill_file
from lamplighter.app.skill_history import SkillAsk
from lamplighter.app.skill_making import (
    MADE,
    NO_WORDS,
    NOT_IN_USE_YET,
    ONE_LINE,
    PROPOSE_SKILL,
    TAKEN,
)
from lamplighter.app.skill_writes import MOVED
from lamplighter.core import NO_CONFIG, TurnEnd, Waiting
from lamplighter.ports import (
    DeletedThing,
    Failure,
    JsonObject,
    JsonValue,
    Plan,
    ThingName,
    ToolCallPart,
    ToolResult,
)
from tests.link.version_kit import version_stores
from tests.question_kit import of_type, results
from tests.skill_kit import ASKS_FIRST, SkillKit, in_a_run

BODY = "When a made-up log is named, read all of it before you write about it.\n"
LINE = "Read a made-up log whole before writing about it."


def proposed(**fields: JsonValue) -> JsonObject:
    """Give a call as the harness passes it on."""
    made_up: JsonObject = {
        "name": "whole-log",
        "description": LINE,
        "body": BODY,
        "kept_here": False,
        "outside": False,
        "from_chat": "chat-1",
        "from_run": "run-1",
    }
    return {**made_up, **fields}


def skill_call(**fields: JsonValue) -> ToolCallPart:
    """Give the skill as the model asks for it, with nothing the harness puts in."""
    given = {k: proposed(**fields)[k] for k in ("name", "description", "body")}
    return ToolCallPart(id="k1", name=PROPOSE_SKILL, arguments=given)


class Kit(SkillKit):
    """The same kit, asked for new skills only."""

    def plan(self, **fields: JsonValue) -> Plan | str:
        return self.planned(PROPOSE_SKILL, proposed(**fields))

    def made(self, **fields: JsonValue) -> ToolResult:
        return self.done(PROPOSE_SKILL, proposed(**fields))

    def skill(self) -> SkillFile:
        read = read_skill_file(self.in_use("whole-log"))
        assert isinstance(read, SkillFile), read
        return read


def test_the_entry_is_a_standing_change(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    _, entry = kit.tool.list_tools()
    assert entry.spec.name == PROPOSE_SKILL and entry.standing and entry.taints
    assert (entry.action_class, entry.outside) == ("compensable", False)
    assert kit.tool.target(PROPOSE_SKILL, proposed()) == "skill:whole-log"
    found = asyncio.run(kit.tool.call(PROPOSE_SKILL, proposed()))
    assert isinstance(found, ToolResult) and found.is_error


def test_a_new_skill_is_in_use_and_in_your_folder_at_once(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    before = kit.record()

    told = kit.made()

    assert kit.skill() == SkillFile("whole-log", LINE, BODY)
    assert kit.file("whole-log").read_text() == kit.in_use("whole-log")
    # Nothing else of the version in use was changed.
    assert {**kit.record(), "skills": None} == {**before, "skills": None}
    # The run that made it is given the text, so it can follow it now.
    assert told.text.startswith(MADE.format(name="whole-log")) and BODY in told.text
    assert told.clean and kit.told == 1
    held = kit.history("whole-log")
    assert held.current is not None and held.earlier == ()
    assert held.current.author == "lamplighter" and not held.current.unmeasured
    assert held.current.ask == SkillAsk("chat-1", "run-1", ("Made the skill",))


def test_a_long_skill_meets_no_limit_of_a_small_change(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    long = "".join(f"- A made-up pattern, number {n}.\n" for n in range(300))
    kit.made(body=long)
    assert kit.skill().body == long


def test_a_skill_made_after_outside_text_is_marked(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    told = kit.made(outside=True)
    # The text has the mark too, so each run that loads it is marked.
    assert kit.skill().outside and not told.clean


def test_a_description_with_quotes_and_marks_reads_back_as_written(
    tmp_path: Path,
) -> None:
    kit = Kit(tmp_path)
    marked = 'Use it for "made-up" logs: \\ and # and - kept as they are.'
    kit.made(description=marked)
    assert kit.skill().description == marked


@pytest.mark.parametrize("broken", ["Two\nlines.", "A\ttab."])
def test_a_description_that_is_not_one_line_is_refused(
    tmp_path: Path, broken: str
) -> None:
    assert Kit(tmp_path).plan(description=broken) == ONE_LINE


def test_what_cannot_be_made_is_refused_before_you_are_asked(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    assert kit.plan(name="letters") == TAKEN.format(name="letters")
    assert kit.plan(body=" \n") == NO_WORDS
    assert "the name 'Whole-Log' is not" in str(kit.plan(name="Whole-Log"))
    # Longer than a skill may be to be loaded.
    assert str(kit.plan(body="Made up. " * 4_400)).startswith("The config is refused")
    assert kit.told == 0 and not kit.file("whole-log").exists()


def test_a_skill_of_your_own_that_is_not_in_use_is_not_written_over(
    tmp_path: Path,
) -> None:
    kit = Kit(tmp_path)
    mine = "---\nname: whole-log\ndescription: Mine.\n---\nMine.\n"
    kit.write("whole-log", mine)
    assert kit.plan() == NOT_IN_USE_YET.format(name="whole-log")
    assert kit.file("whole-log").read_text() == mine


def test_the_name_of_a_skill_you_deleted_is_not_taken(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    name = ThingName("skill", "whole-log")
    kit.deleted.things[name] = DeletedThing(
        name, "whole-log", False, "2026-01-01T00:00:00Z", kept={}
    )
    assert kit.plan() == (
        "You deleted a skill named whole-log. Bring it back, or pick another name."
    )


def test_no_skill_is_made_before_a_version_is_in_use(tmp_path: Path) -> None:
    tool = Kit(tmp_path / "kit").tool_on(version_stores(tmp_path))
    found = asyncio.run(tool.plan(PROPOSE_SKILL, proposed()))
    assert isinstance(found, ToolResult) and found.text == NO_CONFIG


def test_a_yes_to_a_skill_somebody_made_since_changes_nothing(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    plan = kit.plan()
    assert isinstance(plan, Plan)
    kit.made(body="Another made-up body.\n")
    found = kit.applied(PROPOSE_SKILL, proposed(), plan)
    assert isinstance(found, ToolResult) and found.is_error
    assert kit.skill().body == "Another made-up body.\n"


def test_a_yes_goes_on_after_another_skill_was_changed(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    plan = kit.plan()
    assert isinstance(plan, Plan)
    line: JsonObject = {"old": "", "new": "- Add the date."}
    other: JsonObject = {"skill": "letters", "changes": [line], "said": "Added it"}
    kit.done(CHANGE_SKILL, other)
    found = kit.applied(PROPOSE_SKILL, proposed(), plan)
    assert isinstance(found, ToolResult) and found.effect == "done", found
    assert kit.skill().body == BODY and "- Add the date." in kit.in_use()


def test_a_yes_makes_only_the_text_that_was_shown(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    plan = kit.plan()
    assert isinstance(plan, Plan)
    changed = proposed(body="Not what was shown.\n")
    found = kit.applied(PROPOSE_SKILL, changed, plan)
    assert isinstance(found, ToolResult) and found.text == MOVED
    assert not kit.file("whole-log").exists()


def test_one_cut_off_after_its_file_goes_on_when_asked_again(tmp_path: Path) -> None:
    kit = Kit(tmp_path)

    class Down(InMemoryConfigStore):
        async def put(self, record: JsonObject) -> str | Failure:
            raise KeyboardInterrupt

        async def get(self, config_id: str) -> JsonObject | Failure:
            return await kit.stores.configs.get(config_id)

    stores = dataclasses.replace(kit.stores, configs=Down(refused_config))
    plan = kit.plan()
    assert isinstance(plan, Plan) and plan.probe is not None
    with pytest.raises(KeyboardInterrupt):
        cut_off = kit.tool_on(stores)
        asyncio.run(cut_off.apply(PROPOSE_SKILL, proposed(), plan))
    assert kit.file("whole-log").exists()
    # Nothing is in use, so the harness is told it did not happen.
    assert asyncio.run(kit.tool.check(plan.probe)) is False
    kit.made()
    assert asyncio.run(kit.tool.check(plan.probe)) is True


@pytest.mark.parametrize(("outside", "needs"), [(False, None), (True, "outside_text")])
def test_you_are_asked_once_and_shown_the_skill(
    tmp_path: Path, outside: bool, needs: str | None
) -> None:
    kit = Kit(tmp_path)
    ended, events = in_a_run(kit, skill_call(), (), outside, ASKS_FIRST)
    assert isinstance(ended, Waiting)
    (question,) = of_type(events, "approval_asked")
    assert LINE in str(question.payload["summary"])
    # One press is enough, but not after the chat read text from outside.
    assert question.payload["code_reason"] == needs
    assert not kit.file("whole-log").exists()


def test_a_yes_makes_the_skill_and_a_no_does_not(tmp_path: Path) -> None:
    kit = Kit(tmp_path / "no")
    in_a_run(kit, skill_call(), ("no",), spec=ASKS_FIRST)
    assert not kit.file("whole-log").exists()
    kit = Kit(tmp_path / "yes")
    ended, events = in_a_run(kit, skill_call(), ("yes",), spec=ASKS_FIRST)
    assert isinstance(ended, TurnEnd) and kit.skill().body == BODY
    assert BODY.strip() in str(results(events)[-1]["text"])
    # The version names the chat and the run it was asked for in.
    current = kit.history("whole-log").current
    assert current is not None and current.ask is not None
    assert current.ask.session == events[0].session_id


def test_a_trial_answers_no_to_a_skill_and_makes_nothing(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    trial = dataclasses.replace(ASKS_FIRST, kind="trial")
    ended, events = in_a_run(kit, skill_call(), (), spec=trial)
    assert isinstance(ended, TurnEnd)
    (answered,) = of_type(events, "approval_answered")
    assert (answered.payload["answered_by"], answered.payload["answer"]) == (
        "bench",
        "no",
    )
    assert not kit.file("whole-log").exists()
