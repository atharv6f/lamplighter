"""A skill a chat on this Mac wrote: saved at once, and no other model reads it."""

import asyncio
from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.app import skill_draft
from lamplighter.app.config_change import refused_target
from lamplighter.app.config_record import own_folder_of, read_draft, refused_config
from lamplighter.app.job_tools_parts import NO_SUCH_SKILL
from lamplighter.app.own_context import OwnContext
from lamplighter.app.own_files import open_view
from lamplighter.app.own_undo import OwnStores, OwnUndo
from lamplighter.app.skill_changing import (
    CHANGE_SKILL,
    CHANGED_HERE,
    ONLY_BY_HAND,
)
from lamplighter.app.skill_draft import is_kept, skill_files, with_skill_text
from lamplighter.app.skill_header import (
    let_out,
    turned_off,
    with_kept_mark,
    with_outside_mark,
)
from lamplighter.app.skill_history import skill_rev
from lamplighter.app.skill_making import MADE_HERE, NAME_TAKEN, PROPOSE_SKILL
from lamplighter.app.skills_here import SkillsHere
from lamplighter.ports import (
    Compensated,
    DeletedThing,
    Failure,
    JsonObject,
    JsonValue,
    ThingName,
    ToolResult,
)
from tests.skill_kit import LETTERS, SkillKit
from tests.stub_tools import StubTools
from tests.test_skill_changing import NEW, OLD
from tests.test_skill_changing import asked as change
from tests.test_skill_making import proposed

SECRET = "- Pack the marzipan."


def own(kit: SkillKit, record: JsonObject | None = None) -> OwnContext:
    """Give your own texts as a run of the version in use has them."""
    skills = own_folder_of(record or kit.record()).skills
    return OwnContext(None, skills, (), (), ())


def made_here(kit: SkillKit, **fields: JsonValue) -> ToolResult:
    return kit.done(PROPOSE_SKILL, proposed(body=SECRET, kept_here=True, **fields))


def changed_here(
    kit: SkillKit, old: str = OLD, new: str = NEW, **fields: JsonValue
) -> ToolResult:
    return kit.done(CHANGE_SKILL, change(old, new, kept_here=True, **fields))


def bodies(skills: Sequence[object]) -> str:
    return repr(skills)


def shared_file(kit: SkillKit, name: str = "letters") -> Path:
    return kit.file(name).parent / "SHARED.md"


def draft_is_in_use(kit: SkillKit) -> bool:
    draft = read_draft(kit.stores.settings)
    assert not isinstance(draft, str), draft
    return draft.record == kit.record() and draft.left_out == ()


def test_a_skill_made_here_is_loaded_here_and_named_to_no_other_model(
    tmp_path: Path,
) -> None:
    kit = SkillKit(tmp_path)
    told = made_here(kit)
    assert told.text.startswith(MADE_HERE.format(name="whole-log"))
    texts = own(kit)
    assert "whole-log" in {skill.name for skill in texts.index_here()}
    assert SECRET in bodies(texts.loadable_here())
    assert "whole-log" not in bodies([*texts.index(), *texts.loadable()])
    assert SECRET not in bodies([*texts.index(), *texts.loadable()])
    assert draft_is_in_use(kit)


def test_a_skill_changed_here_stays_as_it_was_for_other_models(tmp_path: Path) -> None:
    kit = SkillKit(tmp_path)
    before = own(kit)
    told = changed_here(kit)
    assert told.text.startswith(CHANGED_HERE.format(name="letters"))
    texts = own(kit)
    assert NEW in bodies(texts.loadable_here())
    assert texts.index() == before.index()
    assert texts.loadable() == before.loadable()
    assert shared_file(kit).read_text() == LETTERS
    assert draft_is_in_use(kit)


def test_a_second_change_here_leaves_the_first_open_text_for_others(
    tmp_path: Path,
) -> None:
    kit = SkillKit(tmp_path)
    before = own(kit)
    changed_here(kit)
    changed_here(kit, NEW, SECRET)
    assert own(kit).loadable() == before.loadable()
    assert SECRET in bodies(own(kit).loadable_here())
    assert shared_file(kit).read_text() == LETTERS


def test_your_switch_turns_off_both_texts(tmp_path: Path) -> None:
    kit = SkillKit(tmp_path)
    changed_here(kit)
    off = with_skill_text(kit.record(), "letters", turned_off(kit.in_use()))
    texts = own(kit, off)
    assert [skill.name for skill in texts.index()] == ["read-first"]
    assert [skill.name for skill in texts.index_here()] == ["read-first"]
    # One that was off already is off for no one once you turn it on.
    first = with_skill_text(kit.record(), "read-first", turned_off(LETTERS))
    later = with_skill_text(first, "read-first", with_kept_mark(LETTERS))
    assert skill_files(later, "read-first")["SHARED.md"] == LETTERS


def test_the_undo_of_a_change_here_leaves_one_text_for_all(tmp_path: Path) -> None:
    kit = SkillKit(tmp_path)
    plan = asyncio.run(kit.tool.plan(CHANGE_SKILL, change(kept_here=True)))
    changed_here(kit)
    assert undone(kit, plan) == LETTERS
    assert not shared_file(kit).exists() and draft_is_in_use(kit)


def test_the_undo_of_a_skill_made_here_takes_it_out(tmp_path: Path) -> None:
    kit = SkillKit(tmp_path)
    plan = asyncio.run(kit.tool.plan(PROPOSE_SKILL, proposed(kept_here=True)))
    kit.done(PROPOSE_SKILL, proposed(kept_here=True))
    undone(kit, plan)
    assert not kit.file("whole-log").parent.exists()


def undone(kit: SkillKit, plan: object) -> str:
    """Take the plan's change back, and give the letters skill as it is then."""
    recipe = getattr(plan, "undo", None)
    assert isinstance(recipe, dict), plan
    # No job is read, so no store of jobs is needed.
    stores = OwnStores(kit.stores, None, kit.stores.clock, lambda: None)  # type: ignore[arg-type]
    done = asyncio.run(OwnUndo(stores, None).compensate(recipe))  # pyright: ignore[reportUnknownArgumentType]
    assert isinstance(done, Compensated), done
    return kit.in_use()


def test_a_chat_elsewhere_is_told_nothing_of_a_skill_kept_here(tmp_path: Path) -> None:
    kit = SkillKit(tmp_path)
    made_here(kit)
    found = kit.planned(CHANGE_SKILL, change(skill="whole-log"))
    others = "letters, read-first"
    assert found == NO_SUCH_SKILL.format(name="whole-log", others=others)
    taken = kit.planned(PROPOSE_SKILL, proposed())
    assert taken == NAME_TAKEN.format(name="whole-log")
    # A chat here is told which it is.
    here = kit.planned(PROPOSE_SKILL, proposed(kept_here=True))
    assert "change_skill" in str(here)


def test_a_chat_elsewhere_does_not_change_a_skill_with_words_kept_here(
    tmp_path: Path,
) -> None:
    kit = SkillKit(tmp_path)
    changed_here(kit)
    # It may not write over words it can't see, nor is it told of them.
    for old in (OLD, NEW):
        assert kit.planned(CHANGE_SKILL, change(old=old)) == ONLY_BY_HAND


@pytest.mark.parametrize("kept_here", [True, False])
def test_the_name_of_a_deleted_skill_kept_here_is_only_taken(
    tmp_path: Path, kept_here: bool
) -> None:
    kit = SkillKit(tmp_path)
    name = ThingName("skill", "whole-log")
    at = "2026-11-26T07:35:12.000Z"
    kit.deleted.things[name] = DeletedThing(name, name.id, kept_here, at)
    found = kit.planned(PROPOSE_SKILL, proposed())
    assert (found == NAME_TAKEN.format(name="whole-log")) is kept_here
    here = kit.planned(PROPOSE_SKILL, proposed(kept_here=True))
    assert str(here).startswith("You deleted a skill")


def test_the_loop_never_gives_such_a_skill_to_a_model(tmp_path: Path) -> None:
    kit = SkillKit(tmp_path)
    assert refused_target(kit.record(), "skill", "letters", set()) is None
    changed_here(kit)
    found = refused_target(kit.record(), "skill", "letters", set())
    assert found is not None and "kept on this Mac" in found.message


@pytest.mark.parametrize("written", [0, 1])
def test_a_change_cut_off_at_each_file_goes_on_when_asked_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, written: int
) -> None:
    kit = SkillKit(tmp_path)
    before = own(kit)
    left = [None] * written

    def dying(name: str) -> None:
        real = getattr(skill_draft, name)

        def write(*args: object) -> object:
            if not left:
                raise KeyboardInterrupt
            left.pop()
            return real(*args)

        monkeypatch.setattr(skill_draft, name, write)

    for name in ("put_own_file", "write_own_file"):
        dying(name)
    with pytest.raises(KeyboardInterrupt):
        changed_here(kit)
    # What is on the disk still loads, as the version in use has it.
    assert draft_is_in_use(kit)
    left.extend([None] * 9)
    changed_here(kit)
    assert own(kit).loadable() == before.loadable() and draft_is_in_use(kit)


def test_a_text_left_beside_an_open_skill_means_nothing(tmp_path: Path) -> None:
    kit = SkillKit(tmp_path)
    shared_file(kit).write_text("Left by a write that was cut short.\n")
    assert draft_is_in_use(kit)
    # The next change here writes over it.
    changed_here(kit)
    assert shared_file(kit).read_text() == LETTERS and draft_is_in_use(kit)


def test_a_text_for_others_that_is_not_one_leaves_the_skill_out(tmp_path: Path) -> None:
    kit = SkillKit(tmp_path)
    changed_here(kit)
    for bad in (kit.in_use(), "No header.\n", LETTERS.replace("letters", "other")):
        shared_file(kit).write_text(bad)
        draft = read_draft(kit.stores.settings)
        assert not isinstance(draft, str)
        assert len(draft.left_out) == 1 and "SHARED.md" in draft.left_out[0]
        files: JsonObject = {**skill_files(kit.record(), "letters"), "SHARED.md": bad}
        skills: JsonObject = {"letters": {"files": files}}
        assert refused_config({**kit.record(), "skills": skills}) is not None
    beside: JsonObject = {"SKILL.md": LETTERS, "SHARED.md": LETTERS}
    record: JsonObject = {**kit.record(), "skills": {"letters": {"files": beside}}}
    assert refused_config(record) is not None


def test_the_mark_goes_in_and_out_and_is_no_change_of_the_text() -> None:
    for text in (LETTERS, turned_off(LETTERS), with_outside_mark(LETTERS)):
        kept = with_kept_mark(text)
        assert is_kept(kept) and not is_kept(text)
        assert with_kept_mark(kept) == kept and let_out(kept) == text
        assert skill_rev(kept) == skill_rev(text)


def test_words_written_after_outside_text_are_marked_on_their_own_text(
    tmp_path: Path,
) -> None:
    kit = SkillKit(tmp_path)
    changed_here(kit, outside=True)
    (skill, *_) = own(kit).skills
    shared = open_view(skill)
    assert skill.outside and shared is not None and not shared.outside


def test_only_the_tools_of_a_run_kept_here_load_it(tmp_path: Path) -> None:
    kit = SkillKit(tmp_path)
    made_here(kit)
    tools = SkillsHere(StubTools(kit.stores.clock), own(kit).loadable_here())
    found = asyncio.run(tools.call("load_skill", {"name": "whole-log"}))
    assert not isinstance(found, Failure)
    assert isinstance(found, ToolResult) and SECRET in found.text
