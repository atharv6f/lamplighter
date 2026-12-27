"""What your rules and your answers say of each account's own tools."""

from dataclasses import replace

import pytest

from lamplighter.core import Account, Rule
from lamplighter.core.account_rules import (
    described_for_accounts,
    rules_with_accounts,
    shown_answer,
)
from lamplighter.core.connector_grant import GrantedSet
from lamplighter.core.policy import Verdict, table_decision
from lamplighter.ports import ActionClass

HOME = Account("gmail", "gmail", "Gmail", "Personal")
WORK = Account("gmail2", "gmail", "Gmail", "Work", main=False)
READS = Rule("reads", "allow", action_class="read")


def granted(account: Account, **answers: Verdict) -> GrantedSet:
    tools = (f"{account.id}__draft", f"{account.id}__find")
    said: tuple[tuple[str, Verdict], ...] = tuple(
        (f"{account.id}__{tool}", answer) for tool, answer in answers.items()
    )
    return GrantedSet(f"{account.id}.all", "", tools, account, answers=said)


def decided(
    tool: str, rules: list[Rule], *sets: GrantedSet, kind: ActionClass = "compensable"
) -> str | None:
    changing = [name for each in sets for name in each.tools if name.endswith("draft")]
    return table_decision(
        tool, kind, {}, rules_with_accounts(rules, sets, changing)
    ).decision


def test_a_rule_that_asks_or_refuses_holds_for_every_account_of_its_app() -> None:
    sets = granted(HOME, draft="allow"), granted(WORK, draft="allow")
    asks = [Rule("drafts", "ask", tool="gmail__draft")]
    assert decided("gmail__draft", asks, *sets) == "ask"
    assert decided("gmail2__draft", asks, *sets) == "ask"
    denies = [Rule("drafts", "deny", tool="gmail__draft")]
    assert decided("gmail2__draft", denies, *sets) == "deny"


def test_a_rule_that_allows_holds_for_the_tool_it_names_alone() -> None:
    allows = [Rule("drafts", "allow", tool="gmail__draft")]
    sets = granted(HOME), granted(WORK)
    assert decided("gmail__draft", allows, *sets) == "allow"
    assert decided("gmail2__draft", allows, *sets) != "allow"


def test_an_answer_is_of_one_account() -> None:
    sets = granted(HOME, draft="allow"), granted(WORK, find="ask")
    assert decided("gmail__draft", [READS], *sets) == "allow"
    assert decided("gmail2__draft", [READS], *sets) != "allow"
    assert decided("gmail2__find", [READS], *sets, kind="read") == "ask"
    assert decided("gmail__find", [READS], *sets, kind="read") == "allow"


def test_each_change_in_a_company_s_account_asks() -> None:
    company = granted(replace(WORK, company=True), draft="allow", find="allow")
    assert decided("gmail2__draft", [], company) == "ask"
    assert decided("gmail2__find", [], company, kind="read") == "allow"


@pytest.mark.parametrize(
    ("account", "kind", "said", "shown"),
    [
        (HOME, "read", None, "allow"),
        (HOME, "read", "ask", "ask"),
        (HOME, "compensable", None, "ask"),
        (HOME, "compensable", "allow", "allow"),
        (replace(HOME, company=True), "compensable", "allow", "ask"),
    ],
)
def test_the_answer_shown_is_what_a_run_would_do(
    account: Account, kind: ActionClass, said: Verdict | None, shown: str
) -> None:
    found = shown_answer([READS], account, ("gmail__x", kind), said)
    assert found == shown


def test_a_tool_your_rules_refuse_is_shown_as_never_used() -> None:
    refuses = [READS, Rule("no", "deny", tool="gmail__x")]
    assert shown_answer(refuses, HOME, ("gmail__x", "read"), "allow") == "never"


def test_your_words_for_a_tool_are_each_account_s() -> None:
    words = [("gmail__find", "Look for mail."), ("note", "Note it.")]
    assert described_for_accounts(words, [granted(HOME), granted(WORK)]) == (
        ("gmail__find", "Look for mail."),
        ("gmail2__find", "Look for mail."),
        ("note", "Note it."),
    )


def test_what_nothing_puts_back_asks_whatever_a_rule_allows() -> None:
    allows = [Rule("drafts", "allow", tool="gmail__draft")]
    sent = replace(granted(HOME, draft="allow"), always_ask=("gmail__draft",))
    assert decided("gmail__draft", allows, sent) == "ask"
