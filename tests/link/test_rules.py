"""Your rules and instructions through the link: each change put in use at once."""

import asyncio
import dataclasses
import tomllib
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.app.config_record import read_draft
from lamplighter.app.draft_in_use import version_now
from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.configs import VERSION_COLLECTIONS
from lamplighter.app.link.draft_act import draft_mark
from lamplighter.app.link.rules import (
    FIXED_RULES,
    instructions_get,
    recent_questions,
    rule_list,
    rule_put,
    rule_try,
)
from lamplighter.core.event_types import APPROVAL_ANSWERED
from lamplighter.ports import (
    Failure,
    JsonObject,
    NewEvent,
    ToolCallPart,
    config_record_id,
    rollout_state,
)
from lamplighter.ports.owner_records import (
    InstructionsGetParams,
    InstructionsGetReturns,
    Rule,
    RuleListParams,
    RuleListReturns,
    RulePutParams,
    RuleTryParams,
    RuleTryReturns,
)
from tests.link.made_events import Log
from tests.link.version_kit import (
    VersionLink,
    asked,
    in_use_link,
    refused,
    rows_of,
    version_link,
)

ASK_PUSH = Rule(id="ask_push", decision="ask", tool="shell", shipped=False)
ALLOW_SHELL = Rule(id="all_shell", decision="allow", tool="shell", shipped=False)


def listed(link: VersionLink) -> RuleListReturns:
    found = asyncio.run(rule_list(link.context, RuleListParams()))
    assert isinstance(found, RuleListReturns), found
    return found


def put(link: VersionLink, rule: Rule, mark: str | None = None, **more: Any) -> object:
    shown = listed(link).draft_hash if mark is None else mark
    return link.act("rule.put", rule=rule, draft_hash=shown, **more)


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


def test_the_list_gives_your_rules_the_fixed_ones_and_the_draft_s_mark(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    found = listed(link)
    assert [(rule.id, rule.shipped) for rule in found.rules] == [
        ("reads", True),
        ("file_changes", True),
    ]
    assert found.fixed == FIXED_RULES and found.question_minutes == 30
    now = asyncio.run(version_now(link.stores))
    assert not isinstance(now, Failure)
    assert found.draft_hash == draft_mark(now)


def test_the_list_gives_the_rules_in_force_not_a_hand_edit_of_your_draft(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    link.edit('\n[[policy.rules]]\nid = "by_hand"\ndecision = "deny"\ntool = "shell"\n')
    # The draft holds it, but it is not in force until the draft is in use.
    assert [rule.id for rule in listed(link).rules] == ["reads", "file_changes"]
    link.draft_put_in_use()
    assert [rule.id for rule in listed(link).rules] == [
        "reads",
        "file_changes",
        "by_hand",
    ]


def test_before_any_version_is_in_use_the_list_gives_your_draft(tmp_path: Path) -> None:
    link = version_link(tmp_path)
    link.edit('\n[[policy.rules]]\nid = "by_hand"\ndecision = "deny"\ntool = "shell"\n')
    assert [rule.id for rule in listed(link).rules] == [
        "reads",
        "file_changes",
        "by_hand",
    ]


def test_a_shipped_rule_you_changed_is_yours(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    put(link, Rule(id="reads", decision="ask", action_class="read", shipped=True))
    (reads, _) = listed(link).rules
    assert (reads.decision, reads.shipped) == ("ask", False)


# Changing a rule.


def test_a_rule_that_asks_is_in_use_at_once_with_no_yes(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    assert put(link, ASK_PUSH) == {"at_pos": 0}
    assert file_rules(link) == ["reads", "file_changes", "ask_push"]
    assert in_use_rules(link) == ["reads", "file_changes", "ask_push"]
    assert draft_in_use(link)


def test_a_rule_that_allows_takes_your_presence(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    confirm, lines = asked(put(link, ALLOW_SHELL), "strong")
    assert lines[0] == "A rule is added: allow the tool shell."
    assert file_rules(link) == ["reads", "file_changes"]
    assert put(link, ALLOW_SHELL, confirm=confirm) == {"at_pos": 0}
    assert in_use_rules(link)[-1] == "all_shell"


def test_a_rule_goes_before_the_one_named(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    put(link, ASK_PUSH, before="file_changes")
    assert file_rules(link) == ["reads", "ask_push", "file_changes"]
    # Put again before the first: it moves, and is not doubled.
    # A rule moved among the others may change which rule answers, so it
    # takes your presence.
    confirm, _ = asked(put(link, ASK_PUSH, before="reads"), "strong")
    put(link, ASK_PUSH, before="reads", confirm=confirm)
    assert file_rules(link) == ["ask_push", "reads", "file_changes"]
    assert draft_in_use(link)


def test_a_rule_changed_in_place_keeps_the_file_s_comments(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    link.edit("\n# Made-up note about the push rule.\n")
    put(link, ASK_PUSH)
    denied = Rule(id="ask_push", decision="deny", tool="shell", shipped=False)
    # The hand-written note went in use with the first put, so this one
    # holds no other change, and a deny is done at once.
    assert put(link, denied) == {"at_pos": 0}
    text = link.stores.settings.read_text()
    assert "# Made-up note about the push rule." in text
    assert file_rules(link) == ["reads", "file_changes", "ask_push"]
    assert 'decision = "deny"' in text


def test_a_rule_the_checks_refuse_changes_nothing(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    before = link.stores.settings.read_text()
    for rule in (
        Rule(id="protected_path", decision="ask", tool="shell", shipped=False),
        Rule(id="made_up", decision="ask", tool="made_up_tool", shipped=False),
    ):
        refused(put(link, rule), "bad_setting")
    refused(put(link, ASK_PUSH, before="no_such_rule"), "bad_setting")
    assert link.stores.settings.read_text() == before
    assert len(rows_of(link.stores)) == 1


def test_removing_a_rule_that_allows_is_done_at_once(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    found = link.act("rule.remove", id="file_changes", draft_hash=shown)
    assert found == {"at_pos": 0}
    assert file_rules(link) == in_use_rules(link) == ["reads"]


def test_a_rule_s_card_says_what_it_decides_and_not_its_id(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    _, lines = asked(put(link, ALLOW_SHELL), "strong")
    assert lines[0] == "A rule is added: allow the tool shell."
    assert put(link, ASK_PUSH) == {"at_pos": 0}
    shown = listed(link).draft_hash
    found = link.act("rule.remove", id="ask_push", draft_hash=shown)
    # Taking away a rule that asks gives power back, so it asks for more.
    _, lines = asked(found, "strong")
    assert lines[0] == "A rule is removed: ask you before the tool shell."


def test_removing_a_rule_neither_your_draft_nor_the_one_in_use_holds_is_refused(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    found = link.act("rule.remove", id="no_such_rule", draft_hash=shown)
    refused(found, "changed_since_shown")


def test_other_changes_in_your_draft_are_named_and_go_in_use_too(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    put(link, ASK_PUSH)
    link.edit('\n[[policy.rules]]\nid = "by_hand"\ndecision = "deny"\ntool = "shell"\n')
    confirm, lines = asked(
        put(link, Rule(id="x", decision="deny", tool="shell", shipped=False)), "press"
    )
    assert lines[1:3] == [
        "Your draft goes in use whole, with:",
        "Your rules change.",
    ]
    put(
        link,
        Rule(id="x", decision="deny", tool="shell", shipped=False),
        confirm=confirm,
    )
    assert in_use_rules(link)[-2:] == ["by_hand", "x"]


def test_a_draft_edited_after_you_looked_is_refused(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    link.edit('\n[[policy.rules]]\nid = "by_hand"\ndecision = "deny"\ntool = "shell"\n')
    refused(put(link, ASK_PUSH, mark=shown), "changed_since_shown")


def test_a_repeat_after_a_kill_between_the_file_and_the_override_asks_again(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    confirm, _ = asked(put(link, ALLOW_SHELL, mark=shown), "strong")
    # The file as the act writes it, with nothing put in use: a kill
    # after the write.
    link.edit(
        '\n[[policy.rules]]\nid = "all_shell"\ndecision = "allow"\ntool = "shell"\n'
    )
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    # The challenge died with the process.
    gone = put(after_kill, ALLOW_SHELL, mark=shown, confirm=confirm)
    refused(gone, "challenge_gone")
    # Asked again, the new challenge shows what goes in use.
    confirm, lines = asked(put(after_kill, ALLOW_SHELL, mark=shown), "strong")
    assert "Your draft goes in use whole, with:" in lines
    assert put(after_kill, ALLOW_SHELL, mark=shown, confirm=confirm) == {"at_pos": 0}
    assert file_rules(link).count("all_shell") == 1
    assert in_use_rules(link)[-1] == "all_shell"


def test_a_repeat_after_a_kill_past_the_override_gets_the_answer(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    assert put(link, ASK_PUSH, mark=shown) == {"at_pos": 0}
    count = len(rows_of(link.stores))
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    assert put(after_kill, ASK_PUSH, mark=shown) == {"at_pos": 0}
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


# Your past questions.


def _questions(link: VersionLink, line: str, answers: list[str]) -> None:
    log = Log()
    events = [log.started(), log.run()]
    for number, answer in enumerate(answers, start=1):
        call = ToolCallPart(
            id=f"call-{number}", name="shell", arguments={"command": line}
        )
        events.append(log.replied(call))
        reply_seq = events[-1].seq
        events.append(
            log.question(
                reply_seq,
                call_id=f"call-{number}",
                approval_id=f"q{number}",
                rule_id="no_rule",
                action_class="compensable",
            )
        )
        payload: JsonObject = {
            "approval_id": f"q{number}",
            "answer": answer,
            "answered_by": "you",
        }
        answer_event = log.in_run(APPROVAL_ANSWERED, payload)
        # The id of the press the answer came from, made up.
        events.append(
            dataclasses.replace(answer_event, event_id=f"{number:064x}", cause=None)
        )
    link.saved(events)


def test_a_rule_is_tried_against_your_past_questions(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    _questions(link, "git push", ["yes", "yes", "no"])
    rule = Rule(
        id="push",
        decision="allow",
        tool="shell",
        command=("git", "push"),
        shipped=False,
    )
    found = asyncio.run(rule_try(link.context, RuleTryParams(rule=rule)))
    assert isinstance(found, RuleTryReturns), found
    trial = found.trial
    assert (trial.looked_at, trial.would_remove, trial.against_a_no) == (3, 2, 1)
    assert trial.refused is None
    found = asyncio.run(rule_try(link.context, RuleTryParams(rule=rule, last=1)))
    assert isinstance(found, RuleTryReturns) and found.trial.looked_at == 1


def test_a_rule_that_can_never_be_added_says_why(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    rule = Rule(id="no_rule", decision="allow", tool="shell", shipped=False)
    found = asyncio.run(rule_try(link.context, RuleTryParams(rule=rule)))
    assert isinstance(found, RuleTryReturns), found
    assert found.trial.refused is not None and "no_rule" in found.trial.refused.text


def test_a_line_you_keep_saying_yes_to_is_offered_as_a_rule(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    _questions(link, "git push", ["yes", "yes", "yes"])
    (offer,) = listed(link).suggested
    assert (offer.id, offer.decision, offer.command) == (
        "allow_git",
        "allow",
        ("git", "push"),
    )


def test_a_repeat_of_a_rule_that_allows_after_a_kill_past_the_override_asks_nothing(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    confirm, _ = asked(put(link, ALLOW_SHELL, mark=shown), "strong")
    assert put(link, ALLOW_SHELL, mark=shown, confirm=confirm) == {"at_pos": 0}
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    # No new challenge: the change is in use already.
    assert put(after_kill, ALLOW_SHELL, mark=shown) == {"at_pos": 0}


def test_a_hand_edit_between_the_yes_and_the_write_puts_nothing_in_use(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    params = RulePutParams(
        rule=ASK_PUSH, draft_hash=listed(link).draft_hash, request_id="req-edit"
    )
    plan = asyncio.run(rule_put(link.context, params, "Made-up Mac app"))
    assert isinstance(plan, Plan) and isinstance(plan.way, Written), plan
    link.edit('\n[[policy.rules]]\nid = "by_hand"\ndecision = "deny"\ntool = "shell"\n')
    before = link.stores.settings.read_text()
    found = asyncio.run(_written(plan.way))
    refused(found, "changed_since_shown")
    # Nothing written over your edit, and nothing put in use.
    assert link.stores.settings.read_text() == before
    assert len(rows_of(link.stores)) == 1


def test_a_place_before_a_rule_that_comes_after_this_one(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    put(link, ASK_PUSH, before="reads")
    confirm, _ = asked(put(link, ASK_PUSH, before="file_changes"), "strong")
    put(link, ASK_PUSH, before="file_changes", confirm=confirm)
    assert file_rules(link) == ["reads", "ask_push", "file_changes"]


async def _written(way: Written) -> object:
    return await way.write()


class CountingLog(InMemoryEventLog):
    """The log in memory, counting the sessions read."""

    reads = 0

    async def read(self, session_id: str, after_seq: int) -> Any:
        """Count the read, then read."""
        self.reads += 1
        return await super().read(session_id, after_seq)


def test_the_questions_stop_at_the_sessions_too_old_to_hold_newer_ones() -> None:
    log = CountingLog({}, 200_000)
    # Each session later than the one before.
    for number, session in enumerate(("a" * 64, "b" * 64, "c" * 64)):
        made = Log(session=session, pos=number * 10)
        events = [
            made.started(),
            made.run(),
            made.replied(ToolCallPart(id="call-1", name="shell", arguments={})),
        ]
        events.append(made.question(3))
        for event in events:
            new = NewEvent(
                type=event.type,
                v=event.v,
                payload=event.payload,
                at=event.at,
                run_id=event.run_id,
            )
            assert not isinstance(
                asyncio.run(log.append(session, [new], event.seq - 1)), Failure
            )
    found = asyncio.run(recent_questions(log, 1))
    assert not isinstance(found, Failure) and len(found) == 1
    assert log.reads == 1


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
    put(link, ASK_PUSH)
    assert heard == [VERSION_COLLECTIONS]


def test_a_repeat_after_a_kill_says_the_rule_is_added_as_the_first_try_did(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    shown = listed(link).draft_hash
    link.edit(
        '\n[[policy.rules]]\nid = "all_shell"\ndecision = "allow"\ntool = "shell"\n'
    )
    _, lines = asked(put(link, ALLOW_SHELL, mark=shown), "strong")
    assert lines[0] == "A rule is added: allow the tool shell."
