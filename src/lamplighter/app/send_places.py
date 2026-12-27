"""Finds the place a job may send to by itself, in the account it would send from.

A model gives the place and its name, and a stranger may have told it which. So code
asks the account itself what the place is called, when a job is proposed and again at
your yes. Where the account doesn't say that this name is this place and no other,
no such line is made, and each message goes on asking.
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.places_told import places_told
from lamplighter.ports import (
    Failure,
    JsonValue,
    SendLine,
    SendRule,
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
    "{account} doesn't say that {to} is called {name}, or says it of two places. Look"
    " the place up and give its id and its name just as they stand there, or leave out"
    " sends: the person is asked each time."
)
NOT_LOOKED_UP = "{account} couldn't be asked for the place now: {why}"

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
        kept_here: Callable[[], bool],
    ) -> None:
        """Read through the tools in use, and nothing while all work stays here."""
        self._tools = tools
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
        found: list[SendLine] = []
        for each in asked:
            line = await self._line(from_stored(_Asked, each), accounts, tools)
            if not isinstance(line, SendLine):
                return line
            found.append(line)
        return tuple(found)

    async def _line(
        self, asked: _Asked, accounts: Accounts, tools: ToolProvider | None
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
        if self._kept_here():
            return KEPT_HERE
        there = await _is_there(tools, rule, asked)
        if isinstance(there, str):
            return NOT_LOOKED_UP.format(account=asked.account, why=there)
        if not there:
            return NOT_THERE.format(account=asked.account, to=asked.to, name=asked.name)
        return SendLine(tool, asked.to, asked.name, asked.most)


async def _is_there(tools: ToolProvider, rule: SendRule, asked: _Asked) -> bool | str:
    # Whether the account says that the place has this name, and no other place has,
    # or why it couldn't be asked.
    bare = _bare(asked.name)
    answer = await tools.call(rule.look_up, {rule.query: bare})
    if isinstance(answer, Failure):
        return answer.message
    if not isinstance(answer, ToolResult):
        return "it asked for your confirmation first."
    if answer.is_error:
        return answer.text
    told = places_told(answer.text, rule)
    both_ways = [
        (name, place)
        for name, place in told
        if _bare(name) == bare or place == asked.to
    ]
    fits = bool(both_ways) and all(
        (_bare(name), place) == (bare, asked.to) for name, place in both_ways
    )
    return fits


def _bare(name: str) -> str:
    # A channel is written with its mark or without.
    return name.removeprefix("#")
