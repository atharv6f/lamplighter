"""Your rules and instructions through the link: each change put in use at once."""

import asyncio
import tomllib
from pathlib import Path
from typing import Any

import pytest

from lamplighter.app.config_record import read_draft
from lamplighter.app.draft_in_use import version_now
from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.configs import VERSION_COLLECTIONS
from lamplighter.app.link.draft_act import draft_mark
from lamplighter.app.link.rules import instructions_get, permission_set, rule_list
from lamplighter.ports import Failure, config_record_id, rollout_state
from lamplighter.ports.owner_records import (
    Decision,
    InstructionsGetParams,
    InstructionsGetReturns,
    PermissionKind,
    PermissionSetParams,
    RuleListParams,
    RuleListReturns,
)
from tests.link.version_kit import (
    VersionLink,
    asked,
    in_use_link,
    refused,
    rows_of,
    version_link,
)

BY_HAND = (
    '\n[[policy.rules]]\nid = "by_hand"\ndecision = "deny"\ntool = "read_output"\n'
)
ALLOW_COMMANDS = (
    '\n[[policy.rules]]\nid = "run_commands_shell"\ndecision = "allow"\n'
    'tool = "shell"\n'
)
ALLOWED_LINE = "Run commands: Lamplighter does this without asking you."


def listed(link: VersionLink) -> RuleListReturns:
    found = asyncio.run(rule_list(link.context, RuleListParams()))
    assert isinstance(found, RuleListReturns), found
    return found


def permissions(link: VersionLink) -> dict[str, str | None]:
    return {each.kind: each.decision for each in listed(link).permissions}


def set_to(
    link: VersionLink,
    kind: PermissionKind,
    decision: Decision,
    mark: str | None = None,
    **more: Any,
) -> object:
    shown = listed(link).draft_hash if mark is None else mark
    return link.act(
        "permission.set", kind=kind, decision=decision, draft_hash=shown, **more
    )


def allow_commands(link: VersionLink, mark: str | None = None, **more: Any) -> object:
    return set_to(link, "run_commands", "allow", mark, **more)


def refuse_commands(link: VersionLink, mark: str | None = None, **more: Any) -> object:
    # Takes power away, so it needs no yes.
    return set_to(link, "run_commands", "deny", mark, **more)


def file_rules(link: VersionLink) -> list[str]:
    text = link.stores.settings.read_text()
    return [rule["id"] for rule in tomllib.loads(text)["policy"]["rules"]]


def in_use_rules(link: VersionLink) -> list[str]:
    rows = rows_of(link.stores)
    active = rollout_state(rows).active
    assert active is not None
    record = asyncio.run(link.stores.configs.get(active))
    assert not isinstance(record, Failure), record
    settings = record["settings"]
    assert isinstance(settings, dict)
    policy = settings["policy"]
    assert isinstance(policy, dict) and isinstance(policy["rules"], list)
    return [str(rule["id"]) for rule in policy["rules"] if isinstance(rule, dict)]


def draft_in_use(link: VersionLink) -> bool:
    draft = read_draft(link.stores.settings)
    assert not isinstance(draft, str), draft
    now = asyncio.run(version_now(link.stores))
    assert not isinstance(now, Failure), now
    return config_record_id(draft.record) == now.state.active


# Reading.


def test_the_list_gives_each_kind_of_work_and_leaves_out_what_ships(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    assert permissions(link) == {
        "read_files": "allow",
        "change_files": "allow",
        "read_websites": "allow",
        "save_drafts": "ask",
        "run_commands": "ask",
    }
    found = listed(link)
    assert found.rules == ()
    now = asyncio.run(version_now(link.stores))
    assert not isinstance(now, Failure)
    assert found.draft_hash == draft_mark(now)


def test_the_list_gives_the_rules_in_force_not_a_hand_edit_of_your_draft(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    link.edit(BY_HAND)
    # The draft holds it, but it is not in force until the draft is in use.
    assert listed(link).rules == ()
    link.draft_put_in_use()
    assert [rule.id for rule in listed(link).rules] == ["by_hand"]


def test_before_any_version_is_in_use_the_list_gives_your_draft(tmp_path: Path) -> None:
    link = version_link(tmp_path)
    link.edit(BY_HAND)
    assert [rule.id for rule in listed(link).rules] == ["by_hand"]


def test_a_shipped_rule_changed_by_hand_is_listed_as_yours(tmp_path: Path) -> None:
    link = version_link(tmp_path)
    text = link.stores.settings.read_text()
    edited = text.replace('decision = "allow"', 'decision = "ask"', 1)
    link.stores.settings.write_text(edited)
    (reads,) = listed(link).rules
    assert (reads.id, reads.decision) == ("reads", "ask")
    assert permissions(link)["read_websites"] == "ask"


# Setting a kind of work.


def test_a_refusal_is_in_use_at_once_with_no_yes(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    assert refuse_commands(link) == {"at_pos": 0}
    assert file_rules(link) == ["reads", "file_changes", "run_commands_shell"]
    assert in_use_rules(link) == file_rules(link)
    assert draft_in_use(link)
    assert permissions(link)["run_commands"] == "deny"
    assert listed(link).rules == ()


def test_letting_something_run_unasked_takes_your_presence(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    confirm, lines = asked(allow_commands(link), "strong")
    assert lines == [ALLOWED_LINE]
    assert file_rules(link) == ["reads", "file_changes"]
    assert allow_commands(link, confirm=confirm) == {"at_pos": 0}
    assert permissions(link)["run_commands"] == "allow"


def test_only_a_looser_decision_takes_your_presence(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    done = {"at_pos": 0}
    assert set_to(link, "read_websites", "ask") == done
    assert set_to(link, "read_websites", "deny") == done
    asked(set_to(link, "read_websites", "ask"), "strong")
    asked(set_to(link, "read_websites", "allow"), "strong")
    assert permissions(link)["read_websites"] == "deny"


def test_a_decision_changed_in_place_keeps_the_file_s_comments(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    link.edit("\n# Made-up note about commands.\n")
    set_to(link, "read_websites", "ask")
    before = file_rules(link)
    assert set_to(link, "read_websites", "deny") == {"at_pos": 0}
    assert "# Made-up note about commands." in link.stores.settings.read_text()
    assert file_rules(link) == before


def test_what_a_kind_has_already_changes_nothing(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    before = link.stores.settings.read_text()
    assert set_to(link, "read_files", "allow") == {"at_pos": 0}
    assert link.stores.settings.read_text() == before
    assert len(rows_of(link.stores)) == 1


def test_a_stricter_rule_of_yours_is_named_and_not_worked_round(
    tmp_path: Path,
) -> None:
    link = version_link(tmp_path)
    link.edit(
        '\n[[policy.rules]]\nid = "no_reads"\ndecision = "ask"\naction_class = "read"\n'
    )
    link.draft_put_in_use()
    before = link.stores.settings.read_text()
    refused(set_to(link, "read_websites", "allow"), "bad_setting")
    refused(set_to(link, "read_websites", "skipped"), "bad_setting")
    assert link.stores.settings.read_text() == before


def test_removing_a_rule_that_allows_is_done_at_once(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    found = link.act("rule.remove", id="file_changes", draft_hash=shown)
    assert found == {"at_pos": 0}
    assert file_rules(link) == in_use_rules(link) == ["reads"]


def test_removing_a_rule_neither_your_draft_nor_the_one_in_use_holds_is_refused(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    found = link.act("rule.remove", id="no_such_rule", draft_hash=shown)
    refused(found, "changed_since_shown")


def test_a_removed_rule_s_card_says_what_it_decided_and_not_its_id(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    link.edit(BY_HAND)
    link.draft_put_in_use()
    shown = listed(link).draft_hash
    found = link.act("rule.remove", id="by_hand", draft_hash=shown)
    # Taking away a rule that refuses gives power back, so it asks for more.
    _, lines = asked(found, "strong")
    assert lines[0] == "A rule is removed: refuse the tool read_output."


def test_other_changes_in_your_draft_are_named_and_go_in_use_too(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    link.edit(BY_HAND)
    confirm, lines = asked(refuse_commands(link), "press")
    assert lines[1:3] == [
        "Your draft goes in use whole, with:",
        "Your rules change.",
    ]
    refuse_commands(link, confirm=confirm)
    assert in_use_rules(link)[-2:] == ["by_hand", "run_commands_shell"]


def test_a_draft_edited_after_you_looked_is_refused(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    link.edit(BY_HAND)
    refused(refuse_commands(link, mark=shown), "changed_since_shown")


def test_a_repeat_after_a_kill_between_the_file_and_the_override_asks_again(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    confirm, _ = asked(allow_commands(link, mark=shown), "strong")
    # The file as the act writes it, with nothing put in use: a kill
    # after the write.
    link.edit(ALLOW_COMMANDS)
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    # The challenge died with the process.
    gone = allow_commands(after_kill, mark=shown, confirm=confirm)
    refused(gone, "challenge_gone")
    # Asked again, the new challenge shows what goes in use.
    confirm, lines = asked(allow_commands(after_kill, mark=shown), "strong")
    assert "Your draft goes in use whole, with:" in lines
    assert allow_commands(after_kill, mark=shown, confirm=confirm) == {"at_pos": 0}
    assert file_rules(link).count("run_commands_shell") == 1
    assert in_use_rules(link)[-1] == "run_commands_shell"


def test_a_repeat_after_a_kill_past_the_override_gets_the_answer(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    assert refuse_commands(link, mark=shown) == {"at_pos": 0}
    count = len(rows_of(link.stores))
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    assert refuse_commands(after_kill, mark=shown) == {"at_pos": 0}
    assert len(rows_of(link.stores)) == count


# Your instructions.


def test_instructions_saved_are_in_use_at_once(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    text = "Answer in short sentences.\n"
    found = link.act("instructions.save", text=text, draft_hash=shown)
    assert found == {"at_pos": 0}
    assert (link.stores.own_dir / "AGENTS.md").read_text() == text
    got = asyncio.run(instructions_get(link.context, InstructionsGetParams()))
    assert isinstance(got, InstructionsGetReturns), got
    assert (got.text.text, got.text.source) == (text, "you")
    assert draft_in_use(link)


def test_the_instructions_are_the_ones_in_force_not_a_hand_edit(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    link.stores.own_dir.mkdir(parents=True, exist_ok=True)
    (link.stores.own_dir / "AGENTS.md").write_text("Made-up words by hand.\n")
    got = asyncio.run(instructions_get(link.context, InstructionsGetParams()))
    assert isinstance(got, InstructionsGetReturns), got
    assert got.text.text == ""


def test_empty_instructions_remove_the_file(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    link.act("instructions.save", text="Made up.\n", draft_hash=listed(link).draft_hash)
    link.act("instructions.save", text="", draft_hash=listed(link).draft_hash)
    assert not (link.stores.own_dir / "AGENTS.md").exists()
    assert draft_in_use(link)


# Kills and hand edits.


def test_a_repeat_of_a_rule_that_allows_after_a_kill_past_the_override_asks_nothing(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    confirm, _ = asked(allow_commands(link, mark=shown), "strong")
    assert allow_commands(link, mark=shown, confirm=confirm) == {"at_pos": 0}
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    # No new challenge: the change is in use already.
    assert allow_commands(after_kill, mark=shown) == {"at_pos": 0}


def test_a_hand_edit_between_the_yes_and_the_write_puts_nothing_in_use(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    params = PermissionSetParams(
        kind="run_commands",
        decision="deny",
        draft_hash=listed(link).draft_hash,
        request_id="req-edit",
    )
    plan = asyncio.run(permission_set(link.context, params, "Made-up Mac app"))
    assert isinstance(plan, Plan) and isinstance(plan.way, Written), plan
    link.edit(BY_HAND)
    before = link.stores.settings.read_text()
    found = asyncio.run(_written(plan.way))
    refused(found, "changed_since_shown")
    # Nothing written over your edit, and nothing put in use.
    assert link.stores.settings.read_text() == before
    assert len(rows_of(link.stores)) == 1


async def _written(way: Written) -> object:
    return await way.write()


def test_a_repeat_of_a_remove_after_a_kill_before_the_override_puts_it_in_use(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    # The file as the remove writes it, with nothing put in use.
    text = link.stores.settings.read_text()
    start = text.index('[[policy.rules]]\nid = "file_changes"')
    link.stores.settings.write_text(text[:start])
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    found = after_kill.act("rule.remove", id="file_changes", draft_hash=shown)
    # Your draft differs from the one in use, so a press shows what goes in.
    confirm, lines = asked(found, "press")
    assert lines[:2] == [
        "A rule is removed: allow a reversible write.",
        "Your draft goes in use whole, with:",
    ]
    found = after_kill.act(
        "rule.remove", id="file_changes", draft_hash=shown, confirm=confirm
    )
    assert found == {"at_pos": 0}
    assert in_use_rules(link) == file_rules(link) == ["reads"]


def test_a_repeat_of_a_remove_after_a_kill_past_the_override_gets_the_answer(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    assert link.act("rule.remove", id="file_changes", draft_hash=shown) == {"at_pos": 0}
    count = len(rows_of(link.stores))
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    found = after_kill.act("rule.remove", id="file_changes", draft_hash=shown)
    assert found == {"at_pos": 0}
    assert len(rows_of(link.stores)) == count


def test_a_change_tells_the_pages_that_show_the_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = in_use_link(tmp_path)
    heard: list[object] = []
    monkeypatch.setattr(link.context.signals, "collections_changed", heard.append)
    refuse_commands(link)
    assert heard == [VERSION_COLLECTIONS]
