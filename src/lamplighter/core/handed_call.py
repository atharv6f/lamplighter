"""The run of one call that the app hands over, with no model asked.

You press for a copy of a document in Google Docs, and the app knows the whole
call. So its run starts with that call in a reply that code wrote, and from there
it is a call like any other: you are asked, you can change it or its account, it
runs once whatever is killed, it is listed with what was sent, and its undo is the
same. The run ends with the call's result. Pure.
"""

import dataclasses
from collections.abc import Sequence

from lamplighter.core.account_picks import saved_pick
from lamplighter.core.accounts import Account, full_name
from lamplighter.core.connector_grant import GrantedSet, sets_for
from lamplighter.core.pick_account import FoundBy
from lamplighter.core.policy import HANDED_CALL, Decision
from lamplighter.core.put_aside import FirstReply, reply_by_code, saved_from_code
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import HandedCall, ToolCallPart

# What started such a run.
HANDED = "handed"


def handed_spec(chat: RunSpec, by_hand: Sequence[GrantedSet]) -> RunSpec:
    """Give the spec of a handed call's run, from a chat's.

    It has the tools of each account from its start, with those of the sets
    `by_hand` that no chat has, and nothing that is for a model: no memory, no
    helpers and no tools of the core's own.
    """
    sets = (*chat.connector_sets, *sets_for(by_hand, chat.private))
    return dataclasses.replace(
        chat,
        kind="handed",
        memory=None,
        sub_runs=(),
        site_names=(),
        connector_sets=sets,
        preloaded_sets=tuple(each.name for each in sets),
        screen=None,
        artifact_types=(),
        asks_you=False,
    )


def handed_reply(
    handed: HandedCall, accounts: Sequence[Account], call_id: str
) -> FirstReply:
    """Give the reply that makes the call, in the account it goes to.

    With no account of its app the call keeps the app's own name, which no tool
    has, so it is answered as an unknown one.
    """
    of_app = [each for each in accounts if each.service == handed.service]
    named = next((each for each in of_app if each.id == handed.account), None)
    found = named if handed.account is not None else _picked(of_app)
    account = handed.account or handed.service if found is None else found.id
    call = ToolCallPart(
        id=call_id, name=full_name(account, handed.tool), arguments=handed.arguments
    )
    reply = saved_from_code(reply_by_code([call]))
    if found is None:
        return FirstReply(reply, ())
    several = len(of_app) > 1
    rule: FoundBy = "main" if several else "only"
    if named is not None:
        rule = "there"
    pick = saved_pick(call_id, found, rule, several=several, asked_as=call_id)
    return FirstReply(reply, (pick,))


def _picked(of_app: Sequence[Account]) -> Account | None:
    # The main one, or the first when none is, as when each is used only when you
    # name it: the card names it, and you can move the call to another.
    main = next((each for each in of_app if each.main), None)
    return main or next(iter(of_app), None)


def always_asked(decision: Decision) -> Decision:
    """Give the decision on a handed call: what a rule lets run asks all the same."""
    if decision.decision != "allow":
        return decision
    return Decision("ask", HANDED_CALL, "you are asked before it leaves this Mac")
