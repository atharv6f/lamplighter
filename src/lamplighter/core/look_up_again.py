"""Makes a saved look-up once more, for the round arrow: a read, and no model."""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.accounts import Account, server_of
from lamplighter.core.connector_grant import GrantedSet, sets_for
from lamplighter.core.policy import Rule, table_decision
from lamplighter.ports import Failure, SavedLookUp, ServerQuestion, ToolProvider

# Somebody looks at the round arrow meanwhile.
_LONGEST_WAIT_S = 60.0
NOT_CONNECTED = "The account this came from isn't connected any more."
NOT_ALLOWED = (
    "You turned off what this was looked up with. You can turn it on again on the page"
    " of {account} in Connections."
)
SIGN_IN = "Sign in to {account} again in Connections, then try once more."
NO_ANSWER = "{account} didn't answer. Try again in a moment."
SAID_NO = "{account} couldn't look this up again. The job's next run can put it right."


@dataclass(frozen=True)
class ReadsInUse:
    """The tools there are now, the rules on them, and the accounts they are of."""

    tools: ToolProvider
    rules: Sequence[Rule]
    sets: Sequence[GrantedSet]


@dataclass(frozen=True, slots=True)
class NoAnswer:
    """Why nothing was found, in words for the owner."""

    why: str


@dataclass(frozen=True, slots=True)
class Answered:
    """What the tool gave, and whether only models on this Mac may read its account."""

    text: str
    only_here: bool


async def look_up_again(
    reads: ReadsInUse, look_up: SavedLookUp, kept_here: bool
) -> Answered | NoAnswer:
    """Give what the tool answers now to the very call the run made.

    A tool you turned off stays off. One that asks doesn't ask: the press is
    your yes, and the call is one that was already made as it stands.
    """
    account = _account_of(reads, look_up.tool, kept_here)
    if account is None:
        return NoAnswer(NOT_CONNECTED)
    name = account.called
    entries = {entry.spec.name: entry for entry in reads.tools.list_tools()}
    entry = entries.get(look_up.tool)
    said = table_decision(look_up.tool, "read", look_up.arguments, reads.rules)
    if entry is None or entry.action_class != "read" or said.decision == "deny":
        return NoAnswer(NOT_ALLOWED.format(account=name))
    try:
        async with asyncio.timeout(_LONGEST_WAIT_S):
            answer = await reads.tools.call(look_up.tool, look_up.arguments)
    except TimeoutError:
        return NoAnswer(NO_ANSWER.format(account=name))
    if isinstance(answer, Failure):
        why = SIGN_IN if answer.kind == "needs_user" else NO_ANSWER
        return NoAnswer(why.format(account=name))
    if isinstance(answer, ServerQuestion) or answer.is_error:
        return NoAnswer(SAID_NO.format(account=name))
    return Answered(answer.text, only_here=account.use == "private")


def _account_of(reads: ReadsInUse, tool: str, kept_here: bool) -> Account | None:
    server = server_of(tool)
    return next(
        (
            each.whose
            for each in sets_for(reads.sets, kept_here)
            if each.server == server and tool in each.tools
        ),
        None,
    )
