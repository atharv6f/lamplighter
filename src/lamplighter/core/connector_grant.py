"""Which connector tools a run lists: the granted ones of the loaded sets.

Pure. A run is given its sets at start, and a set is loaded either then
or as its account is opened, by a call of the account's `open_` tool whose
answer was not an error. Every other connector tool is left out of the
list, so a call of it is answered as an unknown tool, whatever the run's
text asks.

A set given at start is listed in the request itself. One that is opened is
described in the answer to its opening, and called through one tool, so the
tools of a chat's requests never change (`account_calls`).
"""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace

from lamplighter.core.event_types import MODEL_RESPONSE, TOOL_RESULT
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import is_whole, tool_calls
from lamplighter.ports import (
    ConnectorServer,
    Event,
    ToolEntry,
    from_stored,
)

# A connector tool's model name is `<server>__<tool>`. No built-in tool,
# memory tool or job tool has two underscores in a row in its name.
SERVER_SEPARATOR = "__"
# The tool that opens an account is named after its server, as `open_gmail`.
# A model finds what it wants by the names it is shown, so each account it can
# use has one there.
_OPEN = "open_"


@dataclass(frozen=True, slots=True)
class GrantedSet:
    """One set a run may load: its full name, what it is for, and its granted tools.

    `name` is `<server>.<set>`. `tools` are the model names of the set's
    rows that the run is granted, sorted, never empty. `title` is what the
    app calls the account, and None for a server you added yourself.
    `reach` is the read that names what the account reaches, such as its
    repositories or calendars, and None for an account with no such read.
    """

    name: str
    about: str
    tools: tuple[str, ...]
    title: str | None = None
    reach: str | None = None

    @property
    def server(self) -> str:
        """The server the set is of."""
        return server_of(self.tools[0])

    @property
    def account(self) -> str:
        """What to call the account in a text."""
        return self.title or self.server.capitalize()


def granted_sets(
    servers: Sequence[ConnectorServer],
    titles: Mapping[str, str],
    reaches: Mapping[str, str],
) -> tuple[GrantedSet, ...]:
    """Give every set of the servers, with all its rows granted, by full name.

    `titles` holds what the app calls the accounts it knows, by server, and
    `reaches` the read that names what an account reaches.
    """
    granted: list[GrantedSet] = []
    for server in servers:
        for each in server.sets:
            tools = sorted(
                row.model_name for row in server.rows if row.set_name == each.full_name
            )
            granted.append(
                GrantedSet(
                    each.full_name,
                    each.about,
                    tuple(tools),
                    titles.get(server.name),
                    reaches.get(server.name),
                )
            )
    return tuple(sorted(granted, key=lambda one: one.name))


def narrowed_sets(
    sets: Sequence[GrantedSet], tools: Sequence[str]
) -> tuple[GrantedSet, ...]:
    """Give each set that holds any of `tools`, with only those of its tools.

    A run given these may call no other tool of the sets, so a job that
    names one tool of a set is not given the rest.
    """
    asked = set(tools)
    narrowed = (
        replace(each, tools=tuple(t for t in each.tools if t in asked)) for each in sets
    )
    return tuple(each for each in narrowed if each.tools)


def account_tools(sets: Sequence[GrantedSet]) -> dict[str, tuple[str, ...]]:
    """Give the granted tools of each account, by its server's name."""
    found: dict[str, tuple[str, ...]] = {}
    for each in sets:
        found[each.server] = (*found.get(each.server, ()), *each.tools)
    return found


def server_of(name: str) -> str:
    """Give the server of a connector tool's name, the part before `__`."""
    return name.split(SERVER_SEPARATOR, 1)[0]


def is_connector_name(name: str) -> bool:
    """Say whether a tool name is a connector tool's."""
    return SERVER_SEPARATOR in name


def open_name(server: str) -> str:
    """Give the name of the tool that opens the server's account."""
    return _OPEN + server


def opens_account(name: str) -> bool:
    """Say whether a tool of this name opens an account. Nothing else is so named."""
    return name.startswith(_OPEN)


def server_opened_by(name: str, sets: Sequence[GrantedSet]) -> str | None:
    """Give the server of the sets that a tool of this name opens, if any."""
    servers = {each.server for each in sets}
    return next((each for each in servers if open_name(each) == name), None)


def loaded_sets(
    sets: Sequence[GrantedSet], preloaded: Sequence[str], events: Sequence[Event]
) -> frozenset[str]:
    """Give the sets loaded in a session: those given at start, and those opened since.

    An account is opened by a call of its `open_` tool whose result is not
    an error, and every one of `sets` that is its own is loaded then. The
    events are the session's, read whole, so a set stays loaded across
    runs and compactions.
    """
    opened = {name for _, name in _answered(events)}
    since = (each.name for each in sets if open_name(each.server) in opened)
    return frozenset((*preloaded, *since))


def opening_results(events: Sequence[Event]) -> frozenset[int]:
    """Give the seqs of the results that opened an account.

    Each holds the only description of the account's tools that the model is
    given, so a request shows it whole.
    """
    return frozenset(seq for seq, name in _answered(events) if opens_account(name))


def _answered(events: Sequence[Event]) -> Iterator[tuple[int, str]]:
    """Give the seq of each result that is no error, with its call's tool.

    A result belongs to the first call of the newest whole reply that has
    its id and no result yet, as the run's view has it, since two calls of
    one reply may share an id.
    """
    calls: list[_Call] = []
    for event in events:
        if event.type == MODEL_RESPONSE:
            reply = from_stored(Reply, event.payload)
            # A reply that is not whole is never answered: its results
            # are the earlier whole reply's.
            if is_whole(reply):
                calls = [_Call(call.id, call.name) for call in tool_calls(reply)]
        elif event.type == TOOL_RESULT:
            call = _unanswered(calls, str(event.payload.get("call_id")))
            if call is None:
                continue
            call.answered = True
            if event.payload.get("is_error") is False:
                yield event.seq, call.name


def loaded_before_reply(
    sets: Sequence[GrantedSet], preloaded: Sequence[str], events: Sequence[Event]
) -> frozenset[str]:
    """Give the sets that were loaded when the newest whole reply was asked for.

    Its calls are checked against the tools its request listed, so an
    account one of its calls opens lists its tools only from the next request.
    """
    for place in range(len(events) - 1, -1, -1):
        event = events[place]
        if event.type == MODEL_RESPONSE and is_whole(from_stored(Reply, event.payload)):
            return loaded_sets(sets, preloaded, events[:place])
    return loaded_sets(sets, preloaded, events)


@dataclass(slots=True)
class _Call:
    """A call of the newest whole reply: its id and its tool."""

    call_id: str
    name: str
    answered: bool = False


def _unanswered(calls: Sequence[_Call], call_id: str) -> _Call | None:
    return next(
        (call for call in calls if call.call_id == call_id and not call.answered),
        None,
    )


def offered_entries(
    listed: Sequence[ToolEntry],
    sets: Sequence[GrantedSet],
    loaded: frozenset[str],
) -> tuple[ToolEntry, ...]:
    """Give the entries a run lists: every one that is not a connector tool's,
    and each granted tool of a loaded set.
    """
    shown = {
        tool for granted in sets if granted.name in loaded for tool in granted.tools
    }
    return tuple(
        entry
        for entry in listed
        if not is_connector_name(entry.spec.name) or entry.spec.name in shown
    )
