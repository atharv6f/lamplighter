"""The `change_skill` tool: the version a yes puts in use, and each refusal."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryConfigStore
from lamplighter.app import skill_writes
from lamplighter.app.config_record import refused_config
from lamplighter.app.draft_in_use import VersionStores
from lamplighter.app.skill_changing import (
    CHANGE_SKILL,
    CHANGED,
    EDITED_BY_HAND,
    OTHERS_FIT,
)
from lamplighter.app.skill_draft import write_skill_text
from lamplighter.app.skill_header import read_skill_file, with_outside_mark
from lamplighter.app.skill_history import SkillAsk, skill_texts
from lamplighter.app.skill_writes import MOVED, ON_TRIAL, REASON, UNREADABLE
from lamplighter.core import NO_CONFIG, TurnEnd, Waiting
from lamplighter.core.arguments_check import problems
from lamplighter.core.skill_lines import NOT_FOUND, PART_OF_A_LINE
from lamplighter.ports import (
    Failure,
    FromChat,
    JsonObject,
    JsonValue,
    OverrideRow,
    Plan,
    ToolCallPart,
    ToolResult,
    config_record_id,
    rollout_state,
)
from tests.link.version_kit import rows_of, version_stores
from tests.question_kit import of_type, results
from tests.rollout_kit import candidate, gate_passed, override, shadow
from tests.skill_kit import ASKS_FIRST, LETTERS, WITH_UNDO, SkillKit, in_a_run

OLD, NEW = "- Sign with a name.", "- Sign with first names."
CHANGED_LETTERS = LETTERS.replace(OLD, NEW)


class Kit(SkillKit):
    """The same kit, asked for changes only."""

    def plan(self, **fields: JsonValue) -> Plan | str:
        return self.planned(CHANGE_SKILL, asked(**fields))

    def apply(self, plan: Plan, **fields: JsonValue) -> ToolResult | Failure:
        return self.applied(CHANGE_SKILL, asked(**fields), plan)

    def changed(self, **fields: JsonValue) -> ToolResult:
        return self.done(CHANGE_SKILL, asked(**fields))


def asked(
    old: JsonValue = OLD, new: JsonValue = NEW, **fields: JsonValue
) -> JsonObject:
    """Give a call as the harness passes it on: one change, unless told others."""
    made_up: JsonObject = {
        "skill": "letters",
        "changes": [{"old": old, "new": new}],
        "what_changed": "Signed with first names",
        "kept_here": False,
        "outside": False,
        "from_chat": "chat-1",
        "from_run": "run-1",
    }
    return {**made_up, **fields}


def test_a_changed_line_is_in_use_and_in_your_folder(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    before = kit.record()
    told = kit.changed()
    # The header, its license too, and every other line are as they were.
    assert kit.in_use() == CHANGED_LETTERS == kit.file("letters").read_text()
    assert {**kit.record(), "skills": None} == {**before, "skills": None}
    assert kit.in_use("read-first") == skill_texts(before)["read-first"]
    last = rows_of(kit.stores)[-1]
    assert isinstance(last, OverrideRow) and last.by == "you"
    assert (last.body.reason, last.body.candidate) == (REASON, None)
    assert last.body.from_chat == FromChat(
        "letters", "chat-1", "run-1", "Signed with first names"
    )
    assert last.body.previous == config_record_id(before)
    # The model is given the whole new text, which the rest of its run works by.
    assert told.text.startswith(CHANGED.format(name="letters"))
    assert NEW in told.text and OLD not in told.text
    assert told.clean and kit.told == 1


def test_the_old_text_is_kept_for_the_way_back(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    kit.changed()
    held = kit.history()
    assert held.current is not None and held.current.text == CHANGED_LETTERS
    assert held.current.author == "lamplighter"
    assert held.current.ask == SkillAsk("chat-1", "run-1", ("Signed with first names",))
    assert [(text.text, text.author) for text in held.earlier] == [(LETTERS, "you")]


def test_all_the_changes_of_one_call_are_one_version(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    rows = len(rows_of(kit.stores))
    kit.changed(
        changes=[
            {"old": OLD, "new": NEW},
            {"old": "", "new": "- Add the date.\n- Add the place."},
            {"old": "- Add the date.", "new": "- Add the day."},
        ]
    )
    assert kit.in_use() == CHANGED_LETTERS + "- Add the day.\n- Add the place.\n"
    assert len(rows_of(kit.stores)) == rows + 1


def test_all_that_one_ask_changes_is_one_version_however_often_it_saves(
    tmp_path: Path,
) -> None:
    kit = Kit(tmp_path)
    kit.changed()
    kit.changed(old="", new="- Add the date.", what_changed="Added the date")
    held = kit.history()
    # The way back leads to before the whole ask.
    assert [text.text for text in held.earlier] == [LETTERS]
    assert held.current is not None and held.current.ask is not None
    assert held.current.ask.said == ("Signed with first names", "Added the date")
    # The next ask makes the next version.
    kit.changed(
        old="", new="- Add the place.", what_changed="Added it", from_run="run-2"
    )
    held = kit.history()
    assert len(held.earlier) == 2
    assert held.current is not None and held.current.ask is not None
    assert held.current.ask.said == ("Added it",)


def test_an_edit_of_yours_inside_an_ask_is_a_version_of_its_own(
    tmp_path: Path,
) -> None:
    kit = Kit(tmp_path)
    kit.changed()
    kit.write("letters", CHANGED_LETTERS + "- Mine.\n")
    kit.use_draft()
    kit.changed(old="", new="- Add the date.")
    assert [text.author for text in kit.history().earlier] == [
        "you",
        "lamplighter",
        "you",
    ]


def test_every_change_that_does_not_fit_is_named_at_once(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    good: JsonObject = {"old": OLD, "new": NEW}
    lost: JsonObject = {"old": "- Not there.", "new": "- New."}
    part: JsonObject = {"old": "one page", "new": "two pages"}
    line = "- Keep it to one page."
    assert kit.plan(changes=[lost, good, part]) == (
        f"Change 1: {NOT_FOUND}\nChange 3: {PART_OF_A_LINE.format(line=line)}\n"
        f"{OTHERS_FIT}"
    )


def test_a_line_is_added_and_taken_out(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    kit.changed(old="", new="- Add the date.")
    assert kit.in_use() == LETTERS + "- Add the date.\n"
    kit.changed(old=OLD, new="")
    assert OLD not in kit.in_use() and "- Add the date." in kit.in_use()


def test_the_model_has_to_say_which_line_it_replaces(tmp_path: Path) -> None:
    entry, _ = Kit(tmp_path).tool.list_tools()
    schema = entry.spec.arguments_schema
    given: JsonObject = {
        "skill": "letters",
        "changes": [{"new": NEW}],
        "what_changed": "x",
    }
    whole: JsonObject = {**given, "changes": [{"old": "", "new": NEW}]}
    assert problems(schema, given) and not problems(schema, whole)


def test_references_stay_and_are_named_to_the_model(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    names = kit.file("letters").parent / "references" / "names.md"
    names.parent.mkdir()
    names.write_text("Made-up names.\n")
    kit.use_draft()
    assert "names.md" in kit.changed().text
    assert names.read_text() == "Made-up names.\n"


def test_a_line_written_after_outside_text_marks_the_skill(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    told = kit.changed(outside=True)
    assert kit.in_use() == with_outside_mark(CHANGED_LETTERS)
    assert not told.clean
    # A clean chat's change keeps the mark, and is itself marked by the text.
    told = kit.changed(old=NEW, new="- Sign it.")
    read = read_skill_file(kit.in_use())
    assert not isinstance(read, str) and read.outside
    assert not told.clean


def test_a_refusal_marks_the_chat_only_when_it_quotes_a_marked_skill(
    tmp_path: Path,
) -> None:
    for text, old, clean in (
        (LETTERS, "one page", True),
        (with_outside_mark(LETTERS), "one page", False),
        (with_outside_mark(LETTERS), "- Not there.", True),
    ):
        kit = Kit(tmp_path / str(len(text)) / old, text)
        found = asyncio.run(kit.tool.plan(CHANGE_SKILL, asked(old=old)))
        assert isinstance(found, ToolResult) and found.clean is clean, (text, old)


def test_the_tool_s_entry_and_target(tmp_path: Path) -> None:
    tool = Kit(tmp_path).tool
    entry, _ = tool.list_tools()
    assert entry.spec.name == CHANGE_SKILL and entry.standing and entry.taints
    assert (entry.action_class, entry.outside) == ("compensable", False)
    assert tool.target(CHANGE_SKILL, asked()) == "skill:letters"
    found = asyncio.run(tool.call(CHANGE_SKILL, asked()))
    assert isinstance(found, ToolResult) and found.is_error


def test_what_cannot_be_changed_is_refused_before_you_are_asked(
    tmp_path: Path,
) -> None:
    kit = Kit(tmp_path)
    before = kit.file("letters").read_text()
    assert kit.plan(skill="letter") == (
        "No skill named letter is in use. The ones in use: letters, read-first."
    )
    assert kit.plan(old="- Not there.") == NOT_FOUND
    line = "- Keep it to one page."
    assert kit.plan(old="one page") == PART_OF_A_LINE.format(line=line)
    # Longer than a skill may be to be loaded.
    huge = "\n".join(["- Made up." * 100] * 100)
    assert str(kit.plan(new=huge)).startswith("The config is refused")
    assert kit.file("letters").read_text() == before and kit.told == 0


def test_with_no_version_in_use_there_is_no_skill_to_change(tmp_path: Path) -> None:
    tool = Kit(tmp_path / "kit").tool_on(version_stores(tmp_path))
    found = asyncio.run(tool.plan(CHANGE_SKILL, asked()))
    assert isinstance(found, ToolResult) and found.text == NO_CONFIG


def test_an_edit_of_yours_not_in_use_yet_is_not_written_over(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    mine = LETTERS + "- A line I am still thinking about.\n"
    kit.write("letters", mine)
    assert kit.plan() == EDITED_BY_HAND
    # Nor is one that your folder's reading leaves out.
    kit.write("letters", "no header")
    assert kit.plan() == EDITED_BY_HAND


def test_an_edit_of_another_skill_stays_out_of_use(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    before = kit.in_use("read-first")
    kit.write("read-first", before + "- Not in use yet.\n")
    kit.changed()
    # You were shown one line of one skill, so only that goes in use.
    assert kit.in_use("read-first") == before
    assert kit.in_use() == CHANGED_LETTERS


def test_settings_that_do_not_load_are_said(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    kit.stores.settings.write_text("not = [toml")
    assert kit.plan() == UNREADABLE


def test_a_change_being_tried_is_not_ended_by_one_from_a_chat(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    active = kit.active()
    assert active is not None
    tried = kit.stores.configs.put(changed_record(kit, "- Tried."))
    config = asyncio.run(tried)
    assert isinstance(config, str)
    kit.append(candidate(config, active, surface="skill", target="letters"))
    kit.append(gate_passed(config, active))
    kit.append(shadow(config))
    assert kit.plan() == ON_TRIAL


def changed_record(kit: Kit, line: str) -> JsonObject:
    """Give the version in use with one more line in the made-up skill."""
    skills: JsonObject = {
        "letters": {"files": {"SKILL.md": f"{LETTERS}{line}\n"}},
        "read-first": {"files": {"SKILL.md": kit.in_use("read-first")}},
    }
    return {**kit.record(), "skills": skills}


def test_a_yes_to_a_skill_that_moved_since_changes_nothing(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    plan = kit.plan()
    assert isinstance(plan, Plan)
    kit.write("letters", LETTERS + "- Yours.\n")
    kit.use_draft()
    found = kit.apply(plan)
    assert isinstance(found, ToolResult) and found.text == MOVED
    assert kit.in_use() == LETTERS + "- Yours.\n"


def test_an_edit_made_while_the_file_is_written_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kit = Kit(tmp_path)
    plan = kit.plan()
    assert isinstance(plan, Plan)

    async def edited_first(
        stores: VersionStores, name: str, old: str | None, new: str
    ) -> Failure | None:
        kit.write("letters", LETTERS + "- Yours.\n")
        return await write_skill_text(stores, name, old, new)

    monkeypatch.setattr(skill_writes, "write_skill_text", edited_first)
    found = kit.apply(plan)
    assert isinstance(found, ToolResult) and found.text == MOVED
    assert kit.in_use() == LETTERS
    assert kit.file("letters").read_text() == LETTERS + "- Yours.\n"


def test_another_version_put_in_use_meanwhile_is_kept(tmp_path: Path) -> None:
    kit = Kit(tmp_path)

    class Slow(InMemoryConfigStore):
        # Another version goes in use between the tool's read and its row.
        async def put(self, record: JsonObject) -> str | Failure:
            other = await kit.stores.configs.put(other_record)
            assert isinstance(other, str)
            row = override(other, await active_of(kit.stores))
            assert await kit.stores.rollout.append(row) is None
            return await kit.stores.configs.put(record)

        async def get(self, config_id: str) -> JsonObject | Failure:
            return await kit.stores.configs.get(config_id)

    other_record = changed_record(kit, "- Other.")
    stores = dataclasses.replace(kit.stores, configs=Slow(refused_config))
    tool = kit.tool_on(stores)
    plan = kit.plan()
    assert isinstance(plan, Plan)
    found = asyncio.run(tool.apply(CHANGE_SKILL, asked(), plan))
    assert isinstance(found, ToolResult) and found.text == MOVED
    assert kit.in_use().endswith("- Other.\n")


async def active_of(stores: VersionStores) -> str | None:
    rows = await stores.rollout.rows()
    assert not isinstance(rows, Failure)
    return rollout_state(rows).active


def test_the_probe_says_whether_the_change_is_in_use(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    plan = kit.plan()
    assert isinstance(plan, Plan) and plan.probe is not None
    assert plan.press_is_enough
    assert asyncio.run(kit.tool.check(plan.probe)) is False
    kit.apply(plan)
    assert asyncio.run(kit.tool.check(plan.probe)) is True
    for other in ({"kind": "job_changed"}, {"settings": "/made-up/elsewhere"}):
        assert asyncio.run(kit.tool.check({**plan.probe, **other})) is None
    kit.changed(old=NEW, new="- Sign it.")
    assert asyncio.run(kit.tool.check(plan.probe)) is None


def test_a_change_cut_off_after_the_file_goes_on_when_asked_again(
    tmp_path: Path,
) -> None:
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
        asyncio.run(cut_off.apply(CHANGE_SKILL, asked(), plan))
    assert kit.file("letters").read_text() == CHANGED_LETTERS
    assert kit.in_use() == LETTERS
    # Nothing is in use, so the harness is told it did not happen.
    assert asyncio.run(kit.tool.check(plan.probe)) is False
    kit.changed()
    assert kit.in_use() == CHANGED_LETTERS


def test_the_probe_waits_for_an_apply_on_its_way(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    seen: list[bool | None] = []
    plan = kit.plan()
    assert isinstance(plan, Plan) and plan.probe is not None

    class Asked(InMemoryConfigStore):
        async def put(self, record: JsonObject) -> str | Failure:
            assert isinstance(plan, Plan) and plan.probe is not None
            seen.append(await tool.check(plan.probe))
            return await kit.stores.configs.put(record)

        async def get(self, config_id: str) -> JsonObject | Failure:
            return await kit.stores.configs.get(config_id)

    stores = dataclasses.replace(kit.stores, configs=Asked(refused_config))
    tool = kit.tool_on(stores)
    asyncio.run(tool.apply(CHANGE_SKILL, asked(), plan))
    assert seen == [None]
    assert asyncio.run(tool.check(plan.probe)) is True


def test_a_row_that_may_have_been_written_is_checked(tmp_path: Path) -> None:
    kit = Kit(tmp_path)

    class Lost(InMemoryConfigStore):
        async def put(self, record: JsonObject) -> str | Failure:
            return Failure("unavailable", "none", "The disk is away.", "made-up")

        async def get(self, config_id: str) -> JsonObject | Failure:
            return await kit.stores.configs.get(config_id)

    stores = dataclasses.replace(kit.stores, configs=Lost(refused_config))
    plan = kit.plan()
    assert isinstance(plan, Plan)
    tool = kit.tool_on(stores)
    found = asyncio.run(tool.apply(CHANGE_SKILL, asked(), plan))
    assert isinstance(found, Failure) and found.effect == "unknown"


def change_call() -> ToolCallPart:
    """Give the change as the model asks for it, with nothing the harness puts in."""
    given = {key: asked()[key] for key in ("skill", "changes", "what_changed")}
    return ToolCallPart(id="k1", name=CHANGE_SKILL, arguments=given)


@pytest.mark.parametrize(("outside", "needs"), [(False, None), (True, "outside_text")])
def test_when_you_are_asked_you_are_shown_both_lines(
    tmp_path: Path, outside: bool, needs: str | None
) -> None:
    kit = Kit(tmp_path)
    ended, events = in_a_run(kit, change_call(), (), outside, ASKS_FIRST)
    assert isinstance(ended, Waiting) and kit.in_use() == LETTERS
    (question,) = of_type(events, "approval_asked")
    assert OLD in str(question.payload["summary"])
    assert NEW in str(question.payload["summary"])
    # One press is enough, but not after the chat read text from outside.
    assert question.payload["code_reason"] == needs


def test_a_yes_changes_the_skill_and_a_no_does_not(tmp_path: Path) -> None:
    kit = Kit(tmp_path / "no")
    in_a_run(kit, change_call(), ("no",), spec=ASKS_FIRST)
    assert kit.in_use() == LETTERS == kit.file("letters").read_text()
    kit = Kit(tmp_path / "yes")
    ended, events = in_a_run(kit, change_call(), ("yes",), spec=ASKS_FIRST)
    assert isinstance(ended, TurnEnd) and kit.in_use() == CHANGED_LETTERS
    assert "tainted" not in results(events)[-1]


def test_a_change_you_asked_for_goes_ahead_with_an_undo(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    ended, events = in_a_run(kit, change_call(), (), spec=WITH_UNDO)
    assert isinstance(ended, TurnEnd) and kit.in_use() == CHANGED_LETTERS
    assert of_type(events, "approval_asked") == []
    [reply] = of_type(events, "reply_ready")
    assert "Undo at the Mac" in str(reply.payload["footer"])
    assert "Cannot undo" not in str(reply.payload["footer"])


def test_a_change_after_words_you_did_not_point_to_asks(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    ended, _ = in_a_run(kit, change_call(), (), outside=True, spec=WITH_UNDO)
    assert isinstance(ended, Waiting) and kit.in_use() == LETTERS
