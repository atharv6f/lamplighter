"""Puts each call of a reply into the account it goes to, before the reply is saved.

The log holds the call under the account's own tool, and an event beside it
that says which account and why. From then on nothing moves the call: the
rules, the question put to you, the change and its undo all go by that name.
"""

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from lamplighter.core import harness_texts
from lamplighter.core.account_calls import (
    USE_ACCOUNT_TOOL,
    ThroughOne,
    apps_with_more,
    through_one,
)
from lamplighter.core.account_picks import (
    given_back,
    pick_of,
    picks_by_reply,
    saved_pick,
)
from lamplighter.core.accounts import (
    Account,
    full_name,
    is_connector_name,
    server_of,
)
from lamplighter.core.answered_calls import AnsweredCall, answered_calls
from lamplighter.core.connect_app import says_connected
from lamplighter.core.connector_grant import accounts_in, loaded_sets
from lamplighter.core.event_types import ACCOUNT_PICKED
from lamplighter.core.offer_replay import typed_part
from lamplighter.core.pick_account import (
    NOT_PICKED,
    AskedCall,
    Pick,
    PickContext,
    people_in,
    pick_account,
)
from lamplighter.core.question import escaped
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import is_whole, tool_calls
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.user_message import is_outside
from lamplighter.ports import (
    USER_MESSAGE,
    Event,
    Failure,
    JsonObject,
    MadeChange,
    ToolCallPart,
    ToolEntry,
)

# How many of the newest changes are read for whom they were written to.
_MOST_WRITTEN = 500
_ONE_WORD = re.compile(r"[A-Za-z0-9.@+_-]{1,100}")


@dataclass(frozen=True, slots=True)
class PlacedReply:
    """A reply with each call in its account, and what to save about the picks."""

    reply: Reply
    picks: tuple[JsonObject, ...]


async def in_their_accounts(
    reply: Reply, events: Sequence[Event], spec: RunSpec, deps: Deps
) -> PlacedReply | Failure:
    """Give the reply with each call through the one tool made in an account.

    `events` are the session's on its live path, up to the request the reply
    answers. A look in several accounts becomes one call for each. A call that
    gets no account stays as it is, and is answered with why.
    """
    accounts = accounts_in(spec.connector_sets)
    if not accounts or not is_whole(reply):
        return PlacedReply(reply, ())
    placing = _Placing(
        accounts,
        _opened(spec, events),
        {entry.spec.name: entry for entry in deps.tools.list_tools()},
        spec,
        events,
        tuple(answered_calls(events)),
    )
    ids = _Ids(reply)
    parts: list[object] = []
    picks: list[JsonObject] = []
    for part in reply.message.parts:
        if not isinstance(part, ToolCallPart):
            parts.append(part)
            continue
        placed = await _placed(part, placing, deps, ids)
        if isinstance(placed, Failure):
            return placed
        parts.extend(placed[0])
        picks.extend(placed[1])
    message = replace(reply.message, parts=tuple(parts))
    return PlacedReply(replace(reply, message=message), tuple(picks))


def not_picked_text(
    call: ToolCallPart, reply_seq: int, events: Sequence[Event], spec: RunSpec
) -> str | None:
    """Give the answer to a call that got no account, or None for any other call."""
    pick = picks_by_reply(events).get(reply_seq, {}).get(call.id)
    asked = through_one(call)
    if pick is None or asked is None:
        return None
    app = pick.app
    accounts = accounts_in(spec.connector_sets)
    listed = accounts_listed([one for one in accounts if one.service == pick.service])
    match pick.rule:
        case "asked_back":
            return harness_texts.account_asked_back(pick.name)
        case "not_here":
            return harness_texts.account_not_here(app, escaped(pick.name), listed)
        case "only_when_named":
            return harness_texts.accounts_only_when_named(app, listed)
        case "no_main":
            return harness_texts.main_account_gone(app, listed)
        case _:
            whose = f"{app}: {pick.name}"
            return harness_texts.not_allowed_there(asked.tool, whose)


def accounts_listed(accounts: Sequence[Account]) -> str:
    """Name accounts in one line: each by your name for it, and its address.

    Someone else may have chosen the name of a workspace, and could write to the
    model in it. So only what is a single word is told, as an address and a login
    are.
    """
    return ", ".join(
        each.name
        if each.address is None or _ONE_WORD.fullmatch(each.address) is None
        else f"{each.name} ({each.address})"
        for each in accounts
    )


@dataclass(frozen=True, slots=True)
class _Placing:
    # What the picks of one reply are made from.
    accounts: tuple[Account, ...]
    opened: frozenset[str]
    entries: Mapping[str, ToolEntry]
    spec: RunSpec
    events: Sequence[Event]
    calls: tuple[AnsweredCall, ...]

    def of_app(self, app: str) -> tuple[Account, ...]:
        """Give the accounts of an app, named by it or by one of its accounts."""
        named = next((each.service for each in self.accounts if each.id == app), app)
        return tuple(each for each in self.accounts if each.service == named)

    def given_at_start(self) -> frozenset[str]:
        """Give the tools whose accounts were chosen as the run was set up."""
        return frozenset(
            tool
            for each in self.spec.connector_sets
            if each.name in self.spec.preloaded_sets
            for tool in each.tools
        )

    def reads(self, name: str) -> bool:
        entry = self.entries.get(name)
        return entry is not None and entry.action_class == "read"


def _opened(spec: RunSpec, events: Sequence[Event]) -> frozenset[str]:
    # The apps the run may call through the one tool now.
    loaded = loaded_sets(spec.connector_sets, spec.preloaded_sets, events)
    return frozenset(
        each.whose.service for each in spec.connector_sets if each.name in loaded
    )


type _Placed = tuple[tuple[ToolCallPart, ...], tuple[JsonObject, ...]]


async def _placed(
    part: ToolCallPart, placing: _Placing, deps: Deps, ids: "_Ids"
) -> _Placed | Failure:
    part = _as_through_one(part, placing)
    asked = through_one(part)
    if asked is None:
        return _given(part, placing, ids)
    accounts = placing.of_app(asked.app)
    if not accounts:
        # No account of the run is of this app, and the step that runs the
        # call says so.
        name = full_name(asked.app, asked.tool)
        return (replace(part, name=name, arguments=asked.arguments),), ()
    if asked.account is not None and not apps_with_more(placing.accounts):
        # The one tool takes no account here, so the call doesn't fit it.
        return (part,), ()
    app = accounts[0].service
    having = frozenset(
        each.id for each in accounts if _has(each, asked.tool, placing.spec)
    )
    if not having or app not in placing.opened:
        name = full_name(app, asked.tool)
        return (replace(part, name=name, arguments=asked.arguments),), ()
    reads = all(placing.reads(full_name(each, asked.tool)) for each in having)
    call = AskedCall(asked.arguments, asked.account, having, reads)
    written = await _written(call, accounts, placing.spec, deps)
    if isinstance(written, Failure):
        return written
    pick = pick_account(call, _context(accounts, placing, written))
    return _split(part, asked, pick, accounts, ids)


def _split(
    part: ToolCallPart,
    asked: ThroughOne,
    pick: Pick,
    accounts: tuple[Account, ...],
    ids: "_Ids",
) -> _Placed:
    several = len(accounts) > 1
    if pick.rule in NOT_PICKED:
        whose = pick.accounts[0] if pick.accounts else accounts[0]
        # With no account to name, it is about the one the model filled in.
        name = whose.name if pick.accounts else asked.account or ""
        part = replace(part, id=ids.own(part.id))
        back = given_back(part.id, whose, name, pick.rule, several=several)
        return (part,), (back,)
    calls: list[ToolCallPart] = []
    picks: list[JsonObject] = []
    first = ids.own(part.id)
    for account in pick.accounts:
        call_id = ids.next_to(first) if calls else first
        name = full_name(account.id, asked.tool)
        calls.append(replace(part, id=call_id, name=name, arguments=asked.arguments))
        picks.append(
            saved_pick(call_id, account, pick.rule, several=several, asked_as=first)
        )
    return tuple(calls), tuple(picks)


class _Ids:
    """The ids of one reply's calls, so that each call with a pick has its own.

    A pick is found again by its call's id, and a server on this Mac may give
    two calls of one reply the same.
    """

    def __init__(self, reply: Reply) -> None:
        self._made = Counter(call.id for call in tool_calls(reply))
        self._taken = set(self._made)

    def own(self, call_id: str) -> str:
        """Give the model's own id for a call, or a new one where it isn't its alone."""
        return call_id if self._made[call_id] == 1 else self.next_to(call_id)

    def next_to(self, call_id: str) -> str:
        """Give a new id made from this one, that no call of the reply has."""
        number = 2
        while f"{call_id}_{number}" in self._taken:
            number += 1
        self._taken.add(f"{call_id}_{number}")
        return f"{call_id}_{number}"


def _as_through_one(part: ToolCallPart, placing: _Placing) -> ToolCallPart:
    # A model may call an opened account's tool by its name, though no request
    # lists it. Only a tool given at the start is called so: any other goes
    # through the one tool, or the model would pick the account itself.
    given = placing.given_at_start()
    if part.arguments is None or not is_connector_name(part.name) or part.name in given:
        return part
    asked: JsonObject = {"tool": part.name, "arguments": part.arguments}
    return replace(part, name=USE_ACCOUNT_TOOL, arguments=asked)


def _given(part: ToolCallPart, placing: _Placing, ids: _Ids) -> _Placed:
    # A change with a tool a job was given by its own name. Its account was
    # chosen as the job was set up, and a question about it still says whose.
    if not is_connector_name(part.name) or placing.reads(part.name):
        return (part,), ()
    server = server_of(part.name)
    whose = next((each for each in placing.accounts if each.id == server), None)
    if whose is None:
        return (part,), ()
    several = len(placing.of_app(whose.service)) > 1
    part = replace(part, id=ids.own(part.id))
    pick = saved_pick(part.id, whose, "given", several=several, asked_as=part.id)
    return (part,), (pick,)


def _has(account: Account, tool: str, spec: RunSpec) -> bool:
    name = full_name(account.id, tool)
    return any(name in each.tools for each in spec.connector_sets)


async def _written(
    call: AskedCall, accounts: tuple[Account, ...], spec: RunSpec, deps: Deps
) -> tuple[MadeChange, ...] | Failure:
    # Read only for a change that could go to more than one account and names
    # people, as only its pick looks at it.
    if call.reads or len(accounts) == 1 or not people_in(call.arguments):
        return ()
    if deps.changes_made is None:
        return ()
    ids = [each.id for each in accounts]
    return await deps.changes_made.newest(ids, spec.private, _MOST_WRITTEN)


def _context(
    accounts: tuple[Account, ...], placing: _Placing, written: Sequence[MadeChange]
) -> PickContext:
    app = accounts[0].service
    picks = [
        (event.seq, pick_of(event))
        for event in placing.events
        if event.type == ACCOUNT_PICKED
    ]
    ids = {each.id for each in accounts}
    changed = [
        (call.seq, server_of(call.name))
        for call in placing.calls
        if is_connector_name(call.name)
        and server_of(call.name) in ids
        and not call.is_error
        and call.name in placing.entries
        and not placing.reads(call.name)
    ]
    named = [
        (seq, pick.account)
        for seq, pick in picks
        if pick.rule == "named" and pick.account in ids
    ]
    message = _newest_message(placing.events)
    since = 0 if message is None else message.seq
    return PickContext(
        accounts=accounts,
        typed=_typed(message),
        calls=placing.calls,
        chat_order=[account for _, account in sorted((*changed, *named))],
        asked_back=any(
            seq > since and pick.rule == "asked_back" and pick.service == app
            for seq, pick in picks
        ),
        written=written,
    )


def _newest_message(events: Sequence[Event]) -> Event | None:
    # A repair, and the word that an app is connected, each go on with what you
    # typed before.
    return next(
        (
            event
            for event in reversed(events)
            if event.type == USER_MESSAGE
            and event.payload.get("repair") is None
            and not _is_connected(event)
        ),
        None,
    )


def _is_connected(message: Event) -> bool:
    answers = message.payload.get("answers")
    text = str(message.payload.get("text"))
    return isinstance(answers, str) and says_connected(text, answers)


def _typed(message: Event | None) -> str:
    """Give your own words of a message, and none for a brief or a forwarded text."""
    if message is None or message.payload.get("channel") is None:
        return ""
    if is_outside(message.payload):
        return ""
    return typed_part(str(message.payload.get("text", "")))
