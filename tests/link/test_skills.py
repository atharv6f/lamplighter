"""Your skills through the link: saved, gone back and removed, each in use at once."""

import asyncio
import dataclasses
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.app import skill_draft
from lamplighter.app.config_record import Draft, own_folder_of, read_draft
from lamplighter.app.folder_writes import write_own_file
from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link import skills
from lamplighter.app.link.configs import VERSION_COLLECTIONS
from lamplighter.app.link.deleted import deleted_list
from lamplighter.app.link.skills import skill_get, skill_list, skills_mark
from lamplighter.app.own_context import loadable
from lamplighter.app.own_files import ReadSkill, open_view
from lamplighter.app.skill_header import skill_file_text, with_outside_mark
from lamplighter.app.skill_history import skill_rev, skill_texts
from lamplighter.app.skill_tools import SkillTools
from lamplighter.core.link import SkillUses, marked
from lamplighter.ports import (
    Failure,
    JsonObject,
    JsonValue,
    Plan,
    RolloutRow,
    ToolCallPart,
    ToolResult,
    inbound_event_id,
    rollout_state,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    DeletedListParams,
    DeletedListReturns,
    SkillFromChat,
    SkillGetParams,
    SkillGetReturns,
    SkillListParams,
    SkillListReturns,
    SkillUse,
)
from tests.fake_clock import FakeClock
from tests.link.act_kit import present
from tests.link.test_skill_uses import saved_again
from tests.link.version_kit import (
    VersionLink,
    asked,
    in_use_link,
    refused,
    rows_of,
    stored,
    version_link,
)
from tests.rollout_kit import (
    candidate,
    gate_passed,
    override,
    report,
    shadow,
    share,
    withdrawn,
)
from tests.skill_kit import Deleted
from tests.span_kit import MadeUpLog

WORDS = "Read the whole file before you change it.\n"
OTHER_WORDS = "Read the file, then change only what was asked.\n"
LINE = "How to change a file with care."


def listed(link: VersionLink) -> SkillListReturns:
    found = asyncio.run(skill_list(link.context, SkillListParams()))
    assert isinstance(found, SkillListReturns), found
    return found


def got(link: VersionLink, name: str = "careful") -> SkillGetReturns:
    found = asyncio.run(skill_get(link.context, SkillGetParams(name=name)))
    assert isinstance(found, SkillGetReturns), found
    return found


def save(
    link: VersionLink,
    text: str = WORDS,
    rev: str | None = None,
    name: str = "careful",
    **more: Any,
) -> object:
    return link.act(
        "skill.save", name=name, description=LINE, text=text, skill_rev=rev, **more
    )


def later(link: VersionLink) -> None:
    # Each config put in use a minute after the one before.
    clock = link.stores.clock
    assert isinstance(clock, FakeClock)
    clock.wall += timedelta(minutes=1)


def skill_file(link: VersionLink, name: str = "careful") -> Path:
    return link.stores.own_dir / "skills" / name / "SKILL.md"


def in_use_skills(link: VersionLink) -> dict[str, str]:
    active = rollout_state(rows_of(link.stores)).active
    assert active is not None
    record = asyncio.run(link.stores.configs.get(active))
    assert not isinstance(record, Failure), record
    return skill_texts(record)


def saved_skill(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    return cast(JsonObject, cast(JsonObject, found)["skill"])


# Saving.


def test_your_edit_keeps_the_mark_of_words_written_after_outside_text(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    file = with_outside_mark(skill_file_text("careful", LINE, WORDS))
    skill_file(link).parent.mkdir(parents=True)
    skill_file(link).write_text(file)
    link.draft_put_in_use()
    save(link, name="plain")
    shown = got(link).skill
    assert shown.read_outside and not got(link, "plain").skill.read_outside
    save(link, OTHER_WORDS, shown.skill_rev)
    assert got(link).text.text == OTHER_WORDS
    assert got(link).skill.read_outside


def test_a_new_skill_is_in_use_at_once_with_no_yes(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    skill = saved_skill(save(link))
    file = skill_file_text("careful", LINE, WORDS)
    assert skill_file(link).read_text() == file
    assert in_use_skills(link) == {"careful": file}
    assert (skill["state"], skill["author"], skill["skill_rev"]) == (
        "in_use",
        "you",
        skill_rev(file),
    )
    read = got(link)
    assert (read.text.text, read.text.source) == (WORDS, "you")
    assert read.skill.description.text == LINE
    assert read.versions == ()


def test_an_edit_keeps_the_text_before_it(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    first = got(link)
    later(link)
    save(link, OTHER_WORDS, first.skill.skill_rev)
    read = got(link)
    assert read.text.text == OTHER_WORDS
    assert [(each.skill_rev, each.text.text) for each in read.versions] == [
        (first.skill.skill_rev, WORDS)
    ]
    assert read.versions[0].saved_at == first.skill.in_use_since
    assert read.skill.in_use_since != first.skill.in_use_since


def test_an_edit_of_a_text_that_changed_since_is_refused(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    shown = got(link).skill.skill_rev
    save(link, OTHER_WORDS, shown)
    refused(save(link, "A third text.\n", shown), "changed_since_shown")
    assert got(link).text.text == OTHER_WORDS


def test_a_new_skill_with_a_name_taken_is_refused(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    refused(save(link, OTHER_WORDS), "changed_since_shown")
    assert got(link).text.text == WORDS


def hand_made(link: VersionLink) -> str:
    # A skill you made in your folder, not in use yet.
    file = skill_file_text("careful", LINE, "Made at the Mac.\n")
    skill_file(link).parent.mkdir(parents=True)
    skill_file(link).write_text(file)
    return file


def test_a_new_skill_does_not_write_over_one_your_draft_holds(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    file = hand_made(link)
    refused(save(link), "changed_since_shown")
    assert skill_file(link).read_text() == file


def test_an_edit_does_not_write_over_a_copy_you_edited_by_hand(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    shown = got(link).skill.skill_rev
    by_hand = skill_file_text("careful", LINE, "Edited at the Mac.\n")
    skill_file(link).write_text(by_hand)
    found = refused(save(link, OTHER_WORDS, shown), "changed_since_shown")
    assert "differs from the one in use" in found.message.text
    assert skill_file(link).read_text() == by_hand


@pytest.mark.parametrize(
    ("name", "line", "text"),
    [
        ("Careful", LINE, WORDS),
        ("careful", "Two\nlines.", WORDS),
        ("careful", LINE, "Read\u200b the file.\n"),
        ("careful", LINE, "x" * 300_000),
    ],
)
def test_a_skill_that_breaks_a_rule_is_refused(
    tmp_path: Path, name: str, line: str, text: str
) -> None:
    link = in_use_link(tmp_path)
    found = link.act("skill.save", name=name, description=line, text=text)
    said = refused(found, "bad_skill").message.text
    assert "quotes" not in said
    assert not (link.stores.own_dir / "skills").exists()


def test_your_other_changes_go_in_use_with_it_and_are_asked_for(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    link.edit(
        '\n[[policy.rules]]\nid = "all_shell"\ndecision = "allow"\ntool = "shell"\n'
    )
    confirm, lines = asked(save(link), "strong")
    assert "Your skill careful gets the text you wrote." in lines
    assert "Your draft goes in use whole, with:" in lines
    saved_skill(save(link, confirm=confirm))
    assert "careful" in in_use_skills(link)


def test_a_save_tells_the_pages_of_the_version_in_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = in_use_link(tmp_path)
    told: list[tuple[str, ...]] = []

    def note(names: tuple[str, ...]) -> None:
        told.append(names)

    monkeypatch.setattr(link.context.signals, "collections_changed", note)
    save(link)
    assert told == [VERSION_COLLECTIONS]


def test_a_repeat_after_a_kill_between_the_file_and_the_override_puts_it_in_use(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    # The file as the act writes it, with nothing put in use: a kill after
    # the write.
    skill_file(link).parent.mkdir(parents=True)
    skill_file(link).write_text(skill_file_text("careful", LINE, WORDS))
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    # Your draft now differs from the one in use, so what goes in use is
    # shown before it does.
    confirm, lines = asked(save(after_kill), "press")
    assert "Your draft goes in use whole, with:" in lines
    saved_skill(save(after_kill, confirm=confirm))
    assert "careful" in in_use_skills(link)


def test_a_repeat_after_a_kill_past_the_override_gets_the_answer(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    save(link)
    shown = got(link).skill.skill_rev
    save(link, OTHER_WORDS, shown)
    count = len(rows_of(link.stores))
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    assert saved_skill(save(after_kill, OTHER_WORDS, shown))["state"] == "in_use"
    assert len(rows_of(link.stores)) == count


# Going back.


def test_going_back_puts_the_earlier_text_in_use(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    first = got(link).skill.skill_rev
    later(link)
    save(link, OTHER_WORDS, first)
    second = got(link).skill.skill_rev
    later(link)
    found = link.act("skill.go_back", name="careful", to=first)
    assert saved_skill(found)["skill_rev"] == first
    read = got(link)
    assert read.text.text == WORDS
    assert [each.skill_rev for each in read.versions] == [second]
    assert skill_file(link).read_text() == skill_file_text("careful", LINE, WORDS)


def test_going_back_to_the_text_in_use_changes_nothing(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    count = len(rows_of(link.stores))
    found = link.act("skill.go_back", name="careful", to=got(link).skill.skill_rev)
    assert saved_skill(found)["state"] == "in_use"
    assert len(rows_of(link.stores)) == count


def test_going_back_to_a_text_it_never_had_is_refused(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    refused(link.act("skill.go_back", name="careful", to="f" * 64), "no_such")


# Removing.


def test_a_removed_skill_is_out_of_use_and_its_texts_are_kept(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    first = got(link).skill.skill_rev
    assert link.act("skill.remove", name="careful") == {"at_pos": 0}
    assert "careful" not in in_use_skills(link)
    assert not skill_file(link).parent.exists()
    refused(
        asyncio.run(skill_get(link.context, SkillGetParams(name="careful"))), "no_such"
    )
    later(link)
    assert bring_back(link) == {"at_pos": 0}
    assert in_use_skills(link) == {"careful": skill_file_text("careful", LINE, WORDS)}
    assert got(link).skill.skill_rev == first


# Bringing back.


def bring_back(link: VersionLink, name: str = "careful", **more: Any) -> object:
    return link.act("deleted.bring_back", thing_kind="skill", id=name, **more)


def deleted_skills(link: VersionLink) -> list[str]:
    found = asyncio.run(deleted_list(link.context, DeletedListParams()))
    assert isinstance(found, DeletedListReturns), found
    return [each.id for each in found.things]


def test_a_removed_skill_is_listed_until_it_is_back(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    assert deleted_skills(link) == []
    link.act("skill.remove", name="careful")
    assert deleted_skills(link) == ["careful"]
    bring_back(link)
    assert deleted_skills(link) == []
    refused(bring_back(link), "no_such")


def test_a_removed_skill_comes_back_with_its_references(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    notes = skill_file(link).parent / "references" / "notes.md"
    notes.parent.mkdir()
    notes.write_text("Made-up notes.\n")
    link.draft_put_in_use()
    link.act("skill.remove", name="careful")
    assert not notes.exists()
    assert bring_back(link) == {"at_pos": 0}
    assert notes.read_text() == "Made-up notes.\n"


def test_a_new_skill_never_takes_the_name_of_a_deleted_one(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    link.act("skill.remove", name="careful")
    said = refused(save(link, OTHER_WORDS), "bad_skill").message.text
    assert said == (
        "You deleted a skill named careful. Bring it back, or pick another name."
    )
    empty_deleted(link)
    said = refused(save(link, OTHER_WORDS), "bad_skill").message.text
    assert said == "You had a skill named careful. Pick another name."
    # Removed again, it was gone already, and nothing of it is kept anew.
    assert link.act("skill.remove", name="careful") == {"at_pos": 0}
    refused(bring_back(link), "no_such")


def deleted_mark(link: VersionLink) -> str:
    found = asyncio.run(deleted_list(link.context, DeletedListParams()))
    assert isinstance(found, DeletedListReturns), found
    return found.rev


def empty_deleted(link: VersionLink) -> None:
    """Empty the deleted things as they stand, with your yes."""
    expect = deleted_mark(link)
    confirm, _ = asked(link.act("deleted.empty", expect=expect), "strong")
    found = link.act("deleted.empty", expect=expect, confirm=present(confirm))
    assert found == {"emptied": 1, "at_pos": 0}


def test_going_back_to_a_deleted_skill_s_text_is_refused(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    first = got(link).skill.skill_rev
    link.act("skill.remove", name="careful")
    refused(link.act("skill.go_back", name="careful", to=first), "bad_skill")
    assert "careful" not in in_use_skills(link)


def test_a_deleted_skill_does_not_write_over_one_made_by_hand(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    link.act("skill.remove", name="careful")
    file = hand_made(link)
    refused(bring_back(link), "changed_since_shown")
    assert skill_file(link).read_text() == file
    # Once yours is in use it isn't deleted any more.
    link.draft_put_in_use()
    assert deleted_skills(link) == []


def test_a_skill_brought_back_again_after_a_kill_goes_in_use(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    link.act("skill.remove", name="careful")
    # The file is back and nothing else: a kill after the write.
    skill_file(link).parent.mkdir(parents=True)
    skill_file(link).write_text(skill_file_text("careful", LINE, WORDS))
    confirm, _ = asked(bring_back(link), "press")
    assert bring_back(link, confirm=confirm) == {"at_pos": 0}
    assert "careful" in in_use_skills(link)
    assert deleted_skills(link) == []


# Removing again.


def test_removing_a_skill_out_of_use_changes_nothing(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    count = len(rows_of(link.stores))
    assert link.act("skill.remove", name="careful") == {"at_pos": 0}
    assert len(rows_of(link.stores)) == count


def test_removing_a_skill_only_your_draft_holds_leaves_it(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    file = hand_made(link)
    assert link.act("skill.remove", name="careful") == {"at_pos": 0}
    assert skill_file(link).read_text() == file


def test_a_remove_repeated_after_a_kill_before_the_override_puts_it_in_use(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    save(link)
    # The files gone, with the skill still in use: a kill after the write.
    skill_file(link).unlink()
    skill_file(link).parent.rmdir()
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    confirm, _ = asked(after_kill.act("skill.remove", name="careful"), "press")
    found = after_kill.act("skill.remove", name="careful", confirm=confirm)
    assert found == {"at_pos": 0}
    assert deleted_skills(after_kill) == ["careful"]
    assert "careful" not in in_use_skills(link)


def test_a_skill_made_again_by_hand_is_kept_when_its_remove_is_cut_short(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    save(link)
    link.act("skill.remove", name="careful")
    empty_deleted(link)
    # Made again, and in use at a later time than the delete.
    file = hand_made(link)
    link.stores.clock.wall += timedelta(days=1)  # type: ignore[attr-defined]
    link.draft_put_in_use()
    assert in_use_skills(link) == {"careful": file}
    # Out of use, with nothing kept: a kill before the save.
    skill_file(link).unlink()
    skill_file(link).parent.rmdir()
    link.draft_put_in_use()
    assert link.act("skill.remove", name="careful") == {"at_pos": 0}
    assert deleted_skills(link) == ["careful"]
    bring_back(link)
    assert in_use_skills(link) == {"careful": file}


def test_a_remove_takes_the_references_before_the_skill_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = in_use_link(tmp_path)
    save(link)
    references = skill_file(link).parent / "references"
    references.mkdir()
    (references / "steps.md").write_text("Made-up steps.\n")
    link.draft_put_in_use()
    removed: list[str] = []

    def noted(own_dir: Path, name: str, *rest: Any) -> object:
        removed.append(name)
        return write_own_file(own_dir, name, *rest)

    monkeypatch.setattr(skill_draft, "write_own_file", noted)
    assert link.act("skill.remove", name="careful") == {"at_pos": 0}
    # A kill between the two leaves a skill that still loads.
    assert removed == [
        "skills/careful/references/steps.md",
        "skills/careful/SKILL.md",
    ]
    assert not skill_file(link).parent.exists()


# The list.


def test_a_skill_your_draft_leaves_out_is_listed_with_why(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    broken = link.stores.own_dir / "skills" / "broken"
    broken.mkdir(parents=True)
    (broken / "notes.txt").write_text("Made up.\n")
    found = listed(link).skills
    assert [(each.name, each.state) for each in found] == [("broken", "left_out")]
    assert found[0].problem is not None
    assert found[0].problem.text == "SKILL.md is missing"


def offer(link: VersionLink, rows: list[RolloutRow]) -> None:
    for row in rows:
        refused_row = asyncio.run(link.stores.rollout.append(row))
        assert refused_row is None, refused_row


def offered_config(link: VersionLink, name: str) -> str:
    active = rollout_state(rows_of(link.stores)).active
    assert active is not None
    record = asyncio.run(link.stores.configs.get(active))
    assert not isinstance(record, Failure), record
    skills = dict(cast(JsonObject, record["skills"]))
    file = skill_file_text(name, "Offered by the model.", "Made-up words.\n")
    skills[name] = {"files": {"SKILL.md": file}}
    return stored(link.stores, {**record, "skills": skills})


def test_offered_skills_come_first_with_their_stage(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    old = rollout_state(rows_of(link.stores)).active
    assert old is not None
    stale = offered_config(link, "stale-now")
    offer(link, [candidate(stale, old, target="stale-now")])
    save(link)
    active = rollout_state(rows_of(link.stores)).active
    assert active is not None
    suggested = offered_config(link, "plan-first")
    tried = offered_config(link, "ask-first")
    ended = offered_config(link, "gone-now")
    offer(
        link,
        [
            candidate(ended, active, target="gone-now"),
            gate_passed(ended, active),
            withdrawn(ended),
            candidate(suggested, active, target="plan-first", from_outside=True),
            candidate(tried, active, target="ask-first"),
            gate_passed(tried, active),
        ],
    )
    found = listed(link).skills
    # The suggestion made from a config no longer in use is gone.
    assert [(each.name, each.state) for each in found] == [
        ("plan-first", "suggested"),
        ("ask-first", "on_trial"),
        ("careful", "in_use"),
    ]
    first = found[0]
    assert (first.author, first.read_outside, first.candidate) == (
        "lamplighter",
        True,
        suggested,
    )
    assert first.description.source == "model"


def in_share_now(link: VersionLink, name: str) -> str:
    # A candidate of the skill in the share stage of its rollout.
    active = rollout_state(rows_of(link.stores)).active
    assert active is not None
    tried = offered_config(link, name)
    shadow_report = report(tried, "shadow")
    offer(
        link,
        [
            candidate(tried, active, target=name),
            gate_passed(tried, active),
            shadow(tried),
            shadow_report,
            share(tried, shadow_report.row_id),
        ],
    )
    return tried


def states(link: VersionLink) -> list[str]:
    return [each.state for each in listed(link).skills]


def test_a_skill_in_its_rollout_is_on_trial(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    in_share_now(link, "test-first")
    assert states(link) == ["on_trial"]


def test_a_skill_whose_share_report_is_in_waits_for_you(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    tried = in_share_now(link, "test-first")
    offer(link, [report(tried, "share")])
    assert states(link) == ["waiting"]


def test_a_skill_whose_share_report_failed_is_still_on_trial(tmp_path: Path) -> None:
    # It is withdrawn at the next tick, not handed to you.
    link = in_use_link(tmp_path)
    tried = in_share_now(link, "test-first")
    offer(link, [report(tried, "share", why="worse")])
    assert states(link) == ["on_trial"]


def test_a_promoted_skill_is_listed_in_use_as_lamplighters(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    active = rollout_state(rows_of(link.stores)).active
    assert active is not None
    made = offered_config(link, "plan-first")
    offer(
        link,
        [
            candidate(made, active, target="plan-first"),
            override(made, active, candidate=made),
        ],
    )
    # The promotion owes your folder the skill's file, which the read does.
    found = listed(link).skills
    assert [(each.name, each.state, each.author) for each in found] == [
        ("plan-first", "in_use", "lamplighter")
    ]
    assert got(link, "plan-first").text.source == "model"
    assert skill_file(link, "plan-first").exists()


def test_the_mark_moves_when_a_skill_changes(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    empty = listed(link).rev
    assert empty == skills_mark(())
    save(link)
    saved = listed(link).rev
    shown = got(link).skill.skill_rev
    save(link, OTHER_WORDS, shown)
    assert len({empty, saved, listed(link).rev}) == 3


def test_reading_a_skill_not_in_use_is_refused(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    found = asyncio.run(skill_get(link.context, SkillGetParams(name="careful")))
    assert isinstance(found, Refusal) and found.reason == "no_such"


# What the review asked to be tested.


def test_a_go_back_repeated_after_a_kill_before_the_override_puts_it_in_use(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    save(link)
    first = got(link).skill.skill_rev
    save(link, OTHER_WORDS, first)
    # The earlier text written, with the later one still in use.
    skill_file(link).write_text(skill_file_text("careful", LINE, WORDS))
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    confirm, _ = asked(
        after_kill.act("skill.go_back", name="careful", to=first), "press"
    )
    found = after_kill.act("skill.go_back", name="careful", to=first, confirm=confirm)
    assert saved_skill(found)["skill_rev"] == first
    assert got(link).text.text == WORDS


def test_a_go_back_does_not_write_over_a_copy_you_edited_by_hand(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    save(link)
    first = got(link).skill.skill_rev
    save(link, OTHER_WORDS, first)
    by_hand = skill_file_text("careful", LINE, "Edited at the Mac.\n")
    skill_file(link).write_text(by_hand)
    refused(link.act("skill.go_back", name="careful", to=first), "changed_since_shown")
    assert skill_file(link).read_text() == by_hand


def test_a_remove_does_not_take_a_copy_you_edited_by_hand(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    by_hand = skill_file_text("careful", LINE, "Edited at the Mac.\n")
    skill_file(link).write_text(by_hand)
    refused(link.act("skill.remove", name="careful"), "changed_since_shown")
    assert skill_file(link).read_text() == by_hand
    assert "careful" in in_use_skills(link)


def test_a_copy_your_draft_leaves_out_stops_a_save(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    skill_file(link).parent.mkdir(parents=True)
    skill_file(link).write_text("Not a header.\n")
    found = refused(save(link), "changed_since_shown")
    assert "is left out" in found.message.text
    assert skill_file(link).read_text() == "Not a header.\n"


def test_an_edit_keeps_the_header_lines_the_app_does_not_show(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    skill_file(link).parent.mkdir(parents=True)
    skill_file(link).write_text(
        f'---\nname: careful\ndescription: "{LINE}"\nlicense: Made-up-1.0\n'
        f"metadata:\n  team: made-up\n---\n{WORDS}"
    )
    link.draft_put_in_use()
    save(link, OTHER_WORDS, got(link).skill.skill_rev)
    text = skill_file(link).read_text()
    assert "license: Made-up-1.0\nmetadata:\n  team: made-up\n" in text
    assert text.endswith(OTHER_WORDS)


def test_saving_a_skill_of_lamplighters_as_it_is_keeps_who_wrote_it(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    active = rollout_state(rows_of(link.stores)).active
    assert active is not None
    made = offered_config(link, "plan-first")
    offer(
        link,
        [
            candidate(made, active, target="plan-first"),
            override(made, active, candidate=made),
        ],
    )
    shown = got(link, "plan-first")
    found = link.act(
        "skill.save",
        name="plan-first",
        description=shown.skill.description.text,
        text=shown.text.text,
        skill_rev=shown.skill.skill_rev,
    )
    skill = saved_skill(found)
    assert (skill["author"], skill["in_use_since"]) == (
        "lamplighter",
        shown.skill.in_use_since,
    )


def test_a_version_says_which_ask_in_a_chat_made_it(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    made_in_a_chat(link, "propose_skill", name="tidy", description=LINE, body=WORDS)
    later(link)
    changes: JsonValue = [{"old": WORDS.strip(), "new": OTHER_WORDS.strip()}]
    said = "Read the file first"
    made_in_a_chat(
        link, "change_skill", skill="tidy", changes=changes, what_changed=said
    )
    read = got(link, "tidy")
    assert read.from_chat == SkillFromChat(
        session="chat-1", said=(marked(said, "model"),)
    )
    (first,) = read.versions
    assert first.from_chat is not None and first.from_chat.session == "chat-1"
    assert (read.skill.author, first.author) == ("lamplighter", "lamplighter")
    # One you wrote on the page came from no chat.
    assert got(link).from_chat is None and got(link).skill.author == "you"


def made_in_a_chat(link: VersionLink, tool: str, **arguments: JsonValue) -> None:
    """Make or change a skill as a chat's tool does once you said yes, a run a call."""
    tools = SkillTools(link.stores, Deleted(), lambda: None)
    marks = {"from_chat": "chat-1", "from_run": f"run-of-{tool}"}
    call = {**arguments, **marks}

    async def both() -> None:
        plan = await tools.plan(tool, call)
        assert isinstance(plan, Plan), plan
        done = await tools.apply(tool, call, plan)
        assert isinstance(done, ToolResult) and done.effect == "done", done

    asyncio.run(both())


def test_the_skills_mark_is_the_lists(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)

    async def marked_now() -> object:
        return await skills.MARKS["skills"](link.context)

    mark = asyncio.run(marked_now())
    assert mark == listed(link).rev != skills_mark(())


def test_a_skill_says_how_often_it_was_used_and_where_last(tmp_path: Path) -> None:
    log = MadeUpLog()
    run = log.run("sess-trip")
    run.start()
    call = ToolCallPart("c1", "load_skill", {"name": "careful"})
    log.add(
        "sess-trip",
        "run-1",
        "user_message",
        {"text": "Go.", "skill": "careful"},
        event_id=inbound_event_id("mac", "asked"),
    )
    run.request()
    run.reply(call, reason="tool_calls")
    loaded = run.ran(call)
    runs = InMemoryEventLog({}, 200_000)
    link = version_link(tmp_path, more=[SkillUses(runs)])
    link.draft_put_in_use()
    save(link)
    unused = got(link).skill
    assert (unused.loaded, unused.asked, unused.last_used) == (0, 0, None)
    before = listed(link).rev

    async def saved() -> None:
        events = [saved_again(event) for event in log.events]
        assert await runs.append("sess-trip", events, 0) == len(events)

    asyncio.run(saved())
    last = SkillUse(session="sess-trip", at=loaded.at, asked=True)
    for skill in (got(link).skill, listed(link).skills[0]):
        assert (skill.loaded, skill.asked, skill.last_used) == (1, 1, last)
    assert listed(link).rev != before


def test_a_link_that_counts_no_uses_says_so_with_none(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    skill = got(link).skill
    assert (skill.loaded, skill.asked, skill.last_used) == (None, None, None)


# The switch.


def switch(link: VersionLink, on: bool) -> object:
    return link.act("skill.switch", name="careful", on=on)


def own_skills(link: VersionLink) -> tuple[ReadSkill, ...]:
    found = read_draft(link.stores.settings)
    assert isinstance(found, Draft), found
    return own_folder_of(found.record).skills


def test_a_skill_turned_off_is_kept_and_no_run_is_offered_it(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    before = got(link)
    later(link)
    skill = saved_skill(switch(link, False))
    assert (skill["on"], skill["state"]) == (False, "in_use")
    assert [each.name for each in own_skills(link)] == ["careful"]
    assert loadable(own_skills(link)) == ()
    read = got(link)
    assert read.text == before.text and read.versions == ()
    assert read.skill == dataclasses.replace(before.skill, on=False)


def test_a_skill_turned_on_again_is_as_it_was(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    file = skill_file(link).read_bytes()
    before = got(link)
    switch(link, False)
    assert saved_skill(switch(link, True))["on"] is True
    assert skill_file(link).read_bytes() == file
    assert got(link) == dataclasses.replace(before, at_pos=got(link).at_pos)
    assert [each.name for each in loadable(own_skills(link))] == ["careful"]


def test_an_edit_and_a_going_back_leave_a_skill_turned_off(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    first = got(link).skill.skill_rev
    switch(link, False)
    later(link)
    assert saved_skill(save(link, OTHER_WORDS, first))["on"] is False
    assert (got(link).skill.on, got(link).text.text) == (False, OTHER_WORDS)
    later(link)
    found = saved_skill(link.act("skill.go_back", name="careful", to=first))
    assert found["on"] is False
    assert (got(link).skill.on, got(link).text.text) == (False, WORDS)


def test_a_switch_that_stands_so_already_changes_nothing(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    rows = rows_of(link.stores)
    # Your edit by hand would refuse a switch, and this is none.
    skill_file(link).write_text(skill_file_text("careful", LINE, "By hand.\n"))
    assert saved_skill(switch(link, True))["on"] is True
    assert rows_of(link.stores) == rows


def test_a_switch_of_a_skill_that_is_not_there_is_refused(tmp_path: Path) -> None:
    refused(switch(in_use_link(tmp_path), False), "no_such")


def test_a_switch_does_not_write_over_a_copy_you_edited_by_hand(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    by_hand = skill_file_text("careful", LINE, "Edited at the Mac.\n")
    skill_file(link).write_text(by_hand)
    refused(switch(link, False), "changed_since_shown")
    assert skill_file(link).read_text() == by_hand


def test_a_skill_with_other_texts_is_read_with_them(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    folder = skill_file(link).parent
    (folder / "references").mkdir(parents=True)
    skill_file(link).write_text(skill_file_text("careful", LINE, WORDS))
    (folder / "references" / "shape.md").write_text("See https://made-up.example/a.\n")
    link.draft_put_in_use()
    read = got(link)
    assert [(file.name, file.text.source) for file in read.files] == [
        ("shape.md", "you")
    ]
    # The sites are named for a skill you did not write yourself.
    assert read.websites == ()


# A skill a chat on this Mac wrote.


def let_out(link: VersionLink, name: str = "careful") -> object:
    return link.act("skill.let_out", name=name)


def kept_skill(link: VersionLink, before: str | None = None) -> None:
    """Have a skill with words of a chat on this Mac, in place of `before` if given."""
    if before is not None:
        save(link, before)
        later(link)
        changes: JsonValue = [{"old": before.strip(), "new": WORDS.strip()}]
        made_in_a_chat(
            link,
            "change_skill",
            skill="careful",
            changes=changes,
            what_changed="Read it all",
            kept_here=True,
        )
    else:
        made_in_a_chat(
            link,
            "propose_skill",
            name="careful",
            description=LINE,
            body=WORDS,
            kept_here=True,
        )
    later(link)


def read_elsewhere(link: VersionLink) -> list[str]:
    """Give the text of each skill as a model that isn't on this Mac may load it."""
    views = [open_view(each) for each in own_skills(link)]
    return [each.body for each in views if each is not None]


def test_a_skill_let_out_is_every_models_and_no_new_version(tmp_path: Path) -> None:
    for before in (None, OTHER_WORDS):
        link = in_use_link(tmp_path / str(before is None))
        kept_skill(link, before)
        kept = got(link)
        assert kept.skill.kept_here and listed(link).skills == (kept.skill,)
        assert read_elsewhere(link) == ([] if before is None else [before])
        skill = saved_skill(let_out(link))
        assert skill["kept_here"] is False
        assert read_elsewhere(link) == [WORDS]
        after = got(link)
        assert after.versions == kept.versions and after.text == kept.text
        assert after.skill == dataclasses.replace(kept.skill, kept_here=False)
        assert not (skill_file(link).parent / "SHARED.md").exists()


def test_letting_out_a_skill_every_model_reads_changes_nothing(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    save(link)
    rows = rows_of(link.stores)
    assert saved_skill(let_out(link))["kept_here"] is False
    assert rows_of(link.stores) == rows
    refused(let_out(link, "gone"), "no_such")


def test_a_skill_let_out_while_turned_off_stays_off(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    kept_skill(link)
    assert saved_skill(switch(link, False))["kept_here"] is True
    skill = saved_skill(let_out(link))
    assert (skill["on"], skill["kept_here"]) == (False, False)
    assert saved_skill(switch(link, True))["kept_here"] is False


def test_your_edit_of_a_skill_kept_here_stays_here(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    kept_skill(link, OTHER_WORDS)
    rev = got(link).skill.skill_rev
    edited = WORDS + "And say what you changed.\n"
    assert saved_skill(save(link, edited, rev))["kept_here"] is True
    assert read_elsewhere(link) == [OTHER_WORDS]


def test_going_back_gives_each_text_as_it_was_last(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    kept_skill(link, OTHER_WORDS)
    kept, (first,) = got(link).skill.skill_rev, got(link).versions
    found = saved_skill(link.act("skill.go_back", name="careful", to=first.skill_rev))
    assert found["kept_here"] is False and read_elsewhere(link) == [OTHER_WORDS]
    later(link)
    found = saved_skill(link.act("skill.go_back", name="careful", to=kept))
    assert found["kept_here"] is True and read_elsewhere(link) == [OTHER_WORDS]


def test_a_deleted_skill_kept_here_stays_so_and_comes_back_so(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    kept_skill(link)
    link.act("skill.remove", name="careful")
    kept = asyncio.run(link.context.own.get(KeptThings).store.kept())
    assert not isinstance(kept, Failure)
    assert [(each.name.id, each.kept_here) for each in kept] == [("careful", True)]
    later(link)
    bring_back(link)
    assert got(link).skill.kept_here and read_elsewhere(link) == []
