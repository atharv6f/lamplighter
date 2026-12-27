"""What your rules and answers say of each account's own tools. Pure.

A rule of yours in the settings names a tool by its app, as
`gmail__create_draft`, and you may have several accounts of it. What you said
on an account's own page is about that account alone. Both become rules for
one tool of one account each, in the table the policy reads. There the
strictest rule still decides, so no answer here makes another rule looser.
"""

from collections.abc import Collection, Sequence
from dataclasses import replace

from lamplighter.core.accounts import (
    Account,
    full_name,
    is_connector_name,
    server_of,
    tool_of,
)
from lamplighter.core.connector_grant import GrantedSet, accounts_in
from lamplighter.core.policy import (
    ACCOUNT_ANSWER,
    ALWAYS_ASKS,
    COMPANY_ACCOUNT,
    Rule,
    Verdict,
    table_decision,
)
from lamplighter.ports import ActionClass
from lamplighter.ports.owner_records import AccountAnswer


def rules_with_accounts(
    rules: Sequence[Rule], sets: Sequence[GrantedSet], changing: Collection[str]
) -> tuple[Rule, ...]:
    """Give your rules with those of the accounts the sets are of.

    A rule that asks or refuses holds for every account of its app, also one
    you added after you wrote it. One that allows holds only for the tool it
    names. `changing` are the tools that change something: each of a company's
    account asks, whatever else is said.
    """
    accounts = accounts_in(sets)
    return (
        *rules,
        *(each for rule in rules for each in _for_the_others(rule, accounts)),
        *(
            Rule(ACCOUNT_ANSWER, said, tool=tool)
            for each in sets
            for tool, said in each.answers
        ),
        *(
            Rule(ALWAYS_ASKS, "ask", tool=tool)
            for each in sets
            for tool in each.always_ask
        ),
        *(
            Rule(COMPANY_ACCOUNT, "ask", tool=tool)
            for each in sets
            if each.whose.company
            for tool in each.tools
            if tool in changing
        ),
    )


def shown_answer(
    rules: Sequence[Rule],
    account: Account,
    tool: tuple[str, ActionClass],
    said: Verdict | None,
) -> AccountAnswer:
    """Give what the table says of an account's tool, a pair of its name and class.

    `said` is your own answer for it, and None before you gave one.
    """
    name, action_class = tool
    answers: tuple[tuple[str, Verdict], ...] = () if said is None else ((name, said),)
    one = GrantedSet(account.id, "", (name,), account, answers=answers)
    changing = () if action_class == "read" else (name,)
    table = rules_with_accounts(rules, [one], changing)
    decided = table_decision(name, action_class, {}, table).decision
    if decided == "deny":
        return "never"
    return "allow" if decided == "allow" else "ask"


def described_for_accounts(
    descriptions: Sequence[tuple[str, str]], sets: Sequence[GrantedSet]
) -> tuple[tuple[str, str], ...]:
    """Give your own descriptions of tools, an app's for each of its accounts."""
    accounts = accounts_in(sets)
    return tuple(
        (name, text)
        for tool, text in descriptions
        for name in (tool, *_in_the_others(tool, accounts))
    )


def _for_the_others(rule: Rule, accounts: Sequence[Account]) -> tuple[Rule, ...]:
    if rule.tool is None or rule.decision == "allow":
        return ()
    return tuple(
        replace(rule, tool=name) for name in _in_the_others(rule.tool, accounts)
    )


def _in_the_others(tool: str, accounts: Sequence[Account]) -> tuple[str, ...]:
    # The same tool in each account of the app but the one named after it.
    if not is_connector_name(tool):
        return ()
    app = server_of(tool)
    return tuple(
        full_name(each.id, tool_of(tool))
        for each in accounts
        if each.service == app and each.id != app
    )
