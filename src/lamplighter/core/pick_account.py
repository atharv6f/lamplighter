"""Picks the account a call goes to, by fixed rules, and says which rule. Pure.

The model never picks. It may pass on an account you named, and even that
counts only when your own words name it. A change goes to one account, by
the first rule that fits:

1. `named`: the one you named in your newest message.
2. `there`: the one that holds the thing the call is about.
3. `chat`: the one this chat last changed something in, or that you last named.
4. `people`: the one last used to write to the same people.
5. `main`: the app's main account.

A look goes to one account by the first two rules, and otherwise to every
account that is used when it fits.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.account_named import account_called, named_accounts
from lamplighter.core.account_places import accounts_holding
from lamplighter.core.accounts import Account, server_of
from lamplighter.core.answered_calls import AnsweredCall
from lamplighter.ports import JsonObject, JsonValue, MadeChange

# Why a call has the account it has. `every` is a look in each account that
# fits, `only` the one there is, and `given` a tool a job was given by name.
type FoundBy = Literal[
    "named", "there", "chat", "people", "main", "every", "only", "given"
]
# Why a call was given back with no account: your message may name one the
# model left out, it named one that isn't here, every account is used only when
# named, the main one can't be used now, or the account it would go to has the
# tool set to Never.
type NotPicked = Literal[
    "asked_back", "not_here", "only_when_named", "no_main", "not_allowed"
]
type PickRule = FoundBy | NotPicked
NOT_PICKED: frozenset[PickRule] = frozenset(
    {"asked_back", "not_here", "only_when_named", "no_main", "not_allowed"}
)

# What a model fills in when it means no account of its own.
_NO_ONE = frozenset({"", "main", "default", "primary", "none", "any", "all"})
_PEOPLE = re.compile(r"^(?:to|cc|bcc)$|attendee|guest|recipient", re.IGNORECASE)
_ADDRESS = re.compile(r"[^\s<>\"',;:()]+@[^\s<>\"',;:()]+\.[^\s<>\"',;:()]+")


@dataclass(frozen=True, slots=True)
class AskedCall:
    """A call as its model asked for it: of an app's tool, in no account yet.

    `said` is the account the model filled in, and `having` the ids of the
    accounts that have the tool. `reads` says it changes nothing.
    """

    arguments: JsonObject
    said: str | None
    having: frozenset[str]
    reads: bool


@dataclass(frozen=True, slots=True)
class PickContext:
    """What the rules read: the app's accounts, your words and the chat so far.

    `accounts` are those the run may use, the main one first. `typed` is what
    you typed in your newest message. `chat_order` holds an account's id each
    time the chat changed something in it or you named it, oldest first.
    `asked_back` says that a call was given back since your message. `written`
    are the changes made before, newest first.
    """

    accounts: tuple[Account, ...]
    typed: str
    calls: Sequence[AnsweredCall]
    chat_order: Sequence[str]
    asked_back: bool
    written: Sequence[MadeChange]


@dataclass(frozen=True, slots=True)
class Pick:
    """The accounts a call goes to, or none, and the rule that says so."""

    accounts: tuple[Account, ...]
    rule: PickRule


def pick_account(call: AskedCall, context: PickContext) -> Pick:
    """Give the account of a change, or each account of a look."""
    said = _said(call, context.accounts)
    if said == "not_here":
        return Pick((), "not_here")
    if len(context.accounts) == 1:
        return _alone(call, context)
    named = (
        (said,)
        if said is not None and said in _named(context, "maybe")
        else _named(context, "surely")
    )
    if named and (said in named or call.reads):
        return _with_tool(named, "named", call)
    if named and not context.asked_back:
        return Pick(named, "asked_back")
    there = accounts_holding(call.arguments, context.calls, context.accounts)
    if len(there) == 1:
        return _with_tool(there, "there", call)
    fits = tuple(each for each in context.accounts if each.use == "fits")
    if not fits:
        return Pick((), "only_when_named")
    return _look(fits, call) if call.reads else _change(fits, call, context)


def people_in(arguments: JsonObject) -> frozenset[str]:
    """Give the addresses a change writes to, from the fields that hold people."""
    return frozenset(_addresses(arguments))


def _said(
    call: AskedCall, accounts: Sequence[Account]
) -> Account | Literal["not_here"] | None:
    asked = (call.said or "").strip()
    # An account may be called one of these words itself, such as Main.
    called = account_called(asked, accounts)
    if called is not None:
        return called
    app = {accounts[0].title.casefold(), accounts[0].service}
    return None if asked.casefold() in _NO_ONE | app else "not_here"


def _alone(call: AskedCall, context: PickContext) -> Pick:
    # With one account there is none to choose, so nothing is asked back. Your
    # words count only for whether it may be used at all, and may name it as
    # loosely as the model could have.
    if context.accounts[0].use == "fits":
        return _with_tool(context.accounts, "only", call)
    if _named(context, "maybe"):
        return _with_tool(context.accounts, "named", call)
    if accounts_holding(call.arguments, context.calls, context.accounts):
        return _with_tool(context.accounts, "there", call)
    return Pick((), "only_when_named")


def _named(
    context: PickContext, sure: Literal["surely", "maybe"]
) -> tuple[Account, ...]:
    return named_accounts(context.typed, context.accounts, sure)


def _with_tool(accounts: tuple[Account, ...], rule: FoundBy, call: AskedCall) -> Pick:
    # An account whose tool is set to Never is said, and no other is used
    # in its place.
    having = tuple(each for each in accounts if each.id in call.having)
    return Pick(having, rule) if having else Pick(accounts, "not_allowed")


def _look(fits: tuple[Account, ...], call: AskedCall) -> Pick:
    found = _with_tool(fits, "every", call)
    alone = found.rule == "every" and len(found.accounts) == 1
    return Pick(found.accounts, "only") if alone else found


def _change(fits: tuple[Account, ...], call: AskedCall, context: PickContext) -> Pick:
    by_id = {each.id: each for each in fits}
    used = next((each for each in reversed(context.chat_order) if each in by_id), None)
    if used is not None:
        return _with_tool((by_id[used],), "chat", call)
    people = people_in(call.arguments) - {
        each.address.casefold() for each in context.accounts if each.address
    }
    for made in context.written:
        writer = by_id.get(server_of(made.tool))
        if writer is not None and people & people_in(made.arguments):
            return _with_tool((writer,), "people", call)
    main = next((each for each in fits if each.main), None)
    # The main account may be held back, and then no other is taken for it.
    return Pick((), "no_main") if main is None else _with_tool((main,), "main", call)


def _addresses(arguments: JsonObject) -> Iterator[str]:
    # The walk keeps its own list of what is left, since a model may nest its
    # arguments deeper than Python calls can.
    left: list[tuple[JsonValue, bool]] = [(arguments, False)]
    while left:
        value, of_people = left.pop()
        match value:
            case dict() as table:
                left.extend(
                    (each, of_people or _PEOPLE.search(name) is not None)
                    for name, each in table.items()
                )
            case list() as items:
                left.extend((each, of_people) for each in items)
            case str() as text if of_people:
                yield from (found.casefold() for found in _ADDRESS.findall(text))
            case _:
                pass
