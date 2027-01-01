"""Each kind of work you set in Settings, as rules of the policy's table."""

import pytest

from lamplighter.app.policy_settings import SHIPPED_RULES
from lamplighter.core.permission_kinds import decision_of, kind_of, with_decision
from lamplighter.core.policy import WEB_READS, Rule, Verdict, table_decision
from lamplighter.ports.owner_records import PERMISSION_KIND_VALUES, PermissionKind

SIPS = Rule("always_sips", "allow", "shell", command=("sips", "*"))
NO_PUSH = Rule("no_push", "deny", "shell", command=("git", "push"))
DECISIONS: tuple[Verdict, ...] = ("allow", "ask", "deny")


def test_as_shipped_no_kind_of_work_asks() -> None:
    # What can't be undone, or leaves this Mac, asks by other rules than these.
    found = {kind: decision_of(kind, SHIPPED_RULES) for kind in PERMISSION_KIND_VALUES}
    assert set(found.values()) == {"allow"}


@pytest.mark.parametrize("kind", PERMISSION_KIND_VALUES)
def test_every_decision_can_follow_every_other(kind: PermissionKind) -> None:
    rules = SHIPPED_RULES
    for decision in (*DECISIONS, *reversed(DECISIONS), "deny", "allow"):
        changed = with_decision(kind, decision, rules)
        assert changed is not None
        assert decision_of(kind, changed) == decision
        # The others are left as they were.
        for other in PERMISSION_KIND_VALUES:
            if other != kind:
                assert decision_of(other, changed) == decision_of(other, rules)
        rules = changed
    assert len({rule.id for rule in rules}) == len(rules)


def test_never_reading_websites_refuses_every_way_to_the_web() -> None:
    rules = with_decision("read_websites", "deny", SHIPPED_RULES)
    assert rules is not None
    for tool in WEB_READS:
        assert table_decision(tool, "read", {}, rules).decision == "deny"
    assert table_decision("read_file", "read", {}, rules).decision == "allow"


def test_a_stricter_decision_takes_no_rule_away() -> None:
    asks = with_decision("run_commands", "ask", [Rule("mine", "allow", "shell")])
    assert asks == (Rule("mine", "ask", "shell"),)


def test_a_rule_for_a_command_stands_beside_the_kind() -> None:
    asks = with_decision("run_commands", "ask", (*SHIPPED_RULES, SIPS, NO_PUSH))
    assert asks is not None and {SIPS, NO_PUSH} <= set(asks)
    assert decision_of("run_commands", asks) == "ask"
    allowed = with_decision("run_commands", "allow", asks)
    assert allowed is not None and {SIPS, NO_PUSH} <= set(allowed)
    push = {"command": "git push"}
    assert table_decision("shell", "irreversible", push, allowed).decision == "deny"
    assert [kind_of(rule) for rule in (SIPS, NO_PUSH)] == [None, None]


def test_a_stricter_rule_for_a_whole_class_is_not_worked_round() -> None:
    rules = (*SHIPPED_RULES, Rule("mine", "ask", action_class="read"))
    assert with_decision("read_websites", "allow", rules) is None
    assert with_decision("read_websites", "deny", rules) is not None


def test_a_kind_whose_tools_differ_has_no_one_decision() -> None:
    rules = (*SHIPPED_RULES, Rule("mine", "deny", "web_fetch"))
    assert decision_of("read_websites", rules) is None
    assert decision_of("read_files", rules) == "allow"


def test_a_new_rule_never_takes_the_id_of_yours() -> None:
    taken = Rule("run_commands_shell", "deny", "load_skill")
    rules = with_decision("run_commands", "allow", [taken])
    assert rules is not None
    assert [rule.id for rule in rules] == ["run_commands_shell", "run_commands_shell_2"]
