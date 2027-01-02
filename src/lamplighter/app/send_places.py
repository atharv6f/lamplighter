"""Finds the place a job may send to by itself, in the account it would send from.

A model gives the place and its name, and a stranger may have told it which. So code
asks the account itself what the place is called, when a job is proposed and again at
your yes. Where the account doesn't say that this name is this place and no other,
no such line is made, and each message goes on asking. An email address has no other
name to ask for: it is shown to you as it stands.
"""

import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.places_told import bare_name, place_called
from lamplighter.core.policy import ACCOUNT_ANSWER, Rule, table_decision
from lamplighter.ports import (
    Failure,
    JsonValue,
    LookUp,
    SendLine,
    ToolProvider,
    ToolResult,
    from_stored,
)

NO_ACCOUNT = (
    "To send by itself, the job needs the account {account} among its accounts."
)
CANT_SEND = (
    "No job can send with {account} by itself. Leave out sends: the person is asked"
    " each time."
)
KEPT_HERE = (
    "All work is kept on this Mac now, so the place can't be looked up. Leave out"
    " sends."
)
NOT_THERE = (
    "{account} doesn't name {to} first when it is asked for {name}, or says that name"
    " of two places. Look the place up and give its id and its name just as they stand"
    " there, or leave out sends: the person is asked each time."
)
ASK_FIRST = (
    "The person said to ask first before {account} is read, so the place can't be"
    " looked up here. Leave out sends."
)
NOT_LOOKED_UP = (
    "{account} couldn't be asked for the place now. Try again later, or leave out"
    " sends: the person is asked each time."
)
NO_ADDRESS = (
    "{to} is not one plain email address, such as mira@example.com. Give the address"
    " alone, one for each place."
)

# One address and nothing else, in plain letters: one of another alphabet can look
# like a person you know.
ONE_ADDRESS = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")

# The names of the tools of each account that the job may use, by what it is called.
type Accounts = Mapping[str, Sequence[str]]
type FindPlaces = Callable[
    [JsonValue, Accounts], Awaitable[tuple[SendLine, ...] | str | Failure]
]


@dataclass(frozen=True, slots=True)
class _Asked:
    # One place as a chat's call gives it. The schema has checked its shape.
    account: str
    to: str
    name: str
    most: int = 1


class SendPlaces:
    """Looks up the places that a job may send to by itself."""

    def __init__(
        self,
        tools: Callable[[], Awaitable[ToolProvider | None | Failure]],
        rules: Callable[[], Awaitable[Sequence[Rule] | Failure]],
        kept_here: Callable[[], bool],
    ) -> None:
        """Read through the tools in use, and nothing while all work stays here.

        `rules` are those in use, your answers for each account among them: a look
        that you want to be asked about is not made.
        """
        self._tools = tools
        self._rules = rules
        self._kept_here = kept_here

    async def lines(
        self, asked: JsonValue, accounts: Accounts
    ) -> tuple[SendLine, ...] | str | Failure:
        """Give a line for each place asked for, or why one can't be made."""
        if not isinstance(asked, list) or not asked:
            return ()
        tools = await self._tools()
        if isinstance(tools, Failure):
            return tools
        rules = await self._rules()
        if isinstance(rules, Failure):
            return rules
        found: list[SendLine] = []
        for each in asked:
            line = await self._line(from_stored(_Asked, each), accounts, tools, rules)
            if not isinstance(line, SendLine):
                return line
            found.append(line)
        return tuple(found)

    async def _line(
        self,
        asked: _Asked,
        accounts: Accounts,
        tools: ToolProvider | None,
        rules: Sequence[Rule],
    ) -> SendLine | str:
        named = accounts.get(asked.account)
        if named is None:
            return NO_ACCOUNT.format(account=asked.account)
        listed = () if tools is None else tools.list_tools()
        able = [
            (each.spec.name, each.sends)
            for each in listed
            if each.sends is not None and each.spec.name in named
        ]
        if tools is None or len(able) != 1:
            return CANT_SEND.format(account=asked.account)
        ((tool, rule),) = able
        look_up = rule.look_up
        if look_up is None:
            return _as_it_stands(tool, asked)
        if self._kept_here():
            return KEPT_HERE
        if _asks_first(look_up.tool, rules):
            return ASK_FIRST.format(account=asked.account)
        there = await _is_there(tools, look_up, asked)
        if there is None:
            return NOT_LOOKED_UP.format(account=asked.account)
        if not there:
            return NOT_THERE.format(account=asked.account, to=asked.to, name=asked.name)
        return SendLine(tool, asked.to, asked.name, asked.most)


def _as_it_stands(tool: str, asked: _Asked) -> SendLine | str:
    # Nothing can say whose address it is, so you are shown the address and no name
    # that a model or a stranger gave it.
    if ONE_ADDRESS.fullmatch(asked.to) is None:
        return NO_ADDRESS.format(to=asked.to)
    return SendLine(tool, asked.to, asked.to, asked.most)


def _asks_first(look_up: str, rules: Sequence[Rule]) -> bool:
    found = table_decision(look_up, "read", {}, rules)
    return found.decision == "deny" or found.rule_id == ACCOUNT_ANSWER


async def _is_there(tools: ToolProvider, look_up: LookUp, asked: _Asked) -> bool | None:
    # Whether the account says that the place has this name, and no other place has,
    # or None when it gave no answer. What it said instead is the account's own
    # words, which nothing here may give as this app's.
    query = bare_name(asked.name)
    answer = await tools.call(look_up.tool, {look_up.query: query})
    if not isinstance(answer, ToolResult) or answer.is_error:
        return None
    return place_called(asked.name, asked.to, answer.text, look_up)
