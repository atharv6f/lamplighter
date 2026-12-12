"""Whether a change of your rule table lets through anything it did not."""

import pytest

from lamplighter.core.link.rule_table_change import table_loosens
from lamplighter.ports.json_value import JsonObject

# Made-up rules, each named by what it does.
ALLOW_READS: JsonObject = {"id": "reads", "decision": "allow", "action_class": "read"}
ASK_SHELL: JsonObject = {"id": "shell_asks", "decision": "ask", "tool": "shell"}
DENY_PUSH: JsonObject = {
    "id": "no_push",
    "decision": "deny",
    "tool": "shell",
    "command": ["git", "push", "*"],
}
DENY_MAIL: JsonObject = {"id": "no_mail", "decision": "deny", "tool": "send_mail"}
ALLOW_FETCH: JsonObject = {"id": "fetch_ok", "decision": "allow", "tool": "web_fetch"}
ASK_FETCH: JsonObject = {"id": "fetch_asks", "decision": "ask", "tool": "web_fetch"}


def table(*rules: JsonObject, minutes: int = 30) -> JsonObject:
    return {"approval_minutes": minutes, "rules": list(rules)}


def with_decision(rule: JsonObject, decision: str) -> JsonObject:
    return {**rule, "decision": decision}


BEFORE = table(ALLOW_READS, DENY_PUSH, ASK_SHELL)


def test_the_same_table_lets_nothing_more_through() -> None:
    assert not table_loosens(BEFORE, BEFORE)


# "A rule that allows adds standing power ... A rule that asks or denies
# takes power away and is a press."


def test_a_new_rule_that_allows_loosens_wherever_it_goes() -> None:
    assert table_loosens(BEFORE, table(ALLOW_READS, DENY_PUSH, ASK_SHELL, ALLOW_FETCH))
    assert table_loosens(BEFORE, table(ALLOW_FETCH, ALLOW_READS, DENY_PUSH, ASK_SHELL))


def test_a_new_rule_that_denies_never_loosens() -> None:
    assert not table_loosens(
        BEFORE, table(DENY_MAIL, ALLOW_READS, DENY_PUSH, ASK_SHELL)
    )
    assert not table_loosens(
        BEFORE, table(ALLOW_READS, DENY_PUSH, ASK_SHELL, DENY_MAIL)
    )


def test_a_new_rule_that_asks_with_no_denying_rule_below_it_does_not_loosen() -> None:
    assert not table_loosens(
        BEFORE, table(ALLOW_READS, DENY_PUSH, ASK_SHELL, ASK_FETCH)
    )


def test_a_new_rule_that_asks_above_a_rule_that_denies_loosens() -> None:
    # Above `no_push`, it would ask where the push was refused.
    assert table_loosens(BEFORE, table(ALLOW_READS, ASK_FETCH, DENY_PUSH, ASK_SHELL))


def test_a_decision_made_stricter_in_place_does_not_loosen() -> None:
    for before, after in (("allow", "ask"), ("allow", "deny"), ("ask", "deny")):
        old = table(with_decision(ASK_SHELL, before))
        new = table(with_decision(ASK_SHELL, after))
        assert not table_loosens(old, new), (before, after)


def test_a_decision_made_looser_in_place_loosens() -> None:
    for before, after in (("deny", "ask"), ("deny", "allow"), ("ask", "allow")):
        old = table(with_decision(ASK_SHELL, before))
        new = table(with_decision(ASK_SHELL, after))
        assert table_loosens(old, new), (before, after)


def test_a_rule_whose_match_changes_loosens_even_with_a_stricter_decision() -> None:
    wider = {**DENY_PUSH, "command": ["git", "*"]}
    assert table_loosens(BEFORE, table(ALLOW_READS, wider, ASK_SHELL))
    other_tool = {**ASK_SHELL, "tool": "read_only_shell", "decision": "deny"}
    assert table_loosens(BEFORE, table(ALLOW_READS, DENY_PUSH, other_tool))


def test_a_kept_rule_moved_among_the_others_loosens() -> None:
    # `shell_asks` above `no_push` asks where the push was refused.
    assert table_loosens(BEFORE, table(ALLOW_READS, ASK_SHELL, DENY_PUSH))


def test_a_rule_added_between_kept_rules_moves_none_of_them() -> None:
    assert not table_loosens(
        BEFORE, table(ALLOW_READS, DENY_MAIL, DENY_PUSH, ASK_SHELL)
    )


# "Removing a rule that allows takes power away. Removing one that asks or
# denies may add it."


def test_removing_a_rule_that_allows_does_not_loosen() -> None:
    assert not table_loosens(BEFORE, table(DENY_PUSH, ASK_SHELL))


@pytest.mark.parametrize("removed", [DENY_PUSH, ASK_SHELL])
def test_removing_a_rule_that_asks_or_denies_loosens(removed: JsonObject) -> None:
    kept = [rule for rule in (ALLOW_READS, DENY_PUSH, ASK_SHELL) if rule is not removed]
    assert table_loosens(BEFORE, table(*kept))


def test_how_long_a_question_stays_open_is_not_looked_at() -> None:
    assert not table_loosens(
        BEFORE, table(ALLOW_READS, DENY_PUSH, ASK_SHELL, minutes=90)
    )


@pytest.mark.parametrize(
    "unreadable",
    [
        None,
        "rules",
        {"rules": "all"},
        {"rules": [{"id": "x", "decision": "maybe"}]},
        {"rules": [{"decision": "deny"}]},
        {"rules": [DENY_PUSH, DENY_PUSH]},
    ],
)
def test_a_table_that_cannot_be_read_counts_as_loosening(unreadable: object) -> None:
    assert table_loosens(BEFORE, unreadable)  # type: ignore[arg-type]
    assert table_loosens(unreadable, BEFORE)  # type: ignore[arg-type]
