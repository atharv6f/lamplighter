"""Which connector tools a run lists: those shown from the start, and loaded sets.

Pure. A run is given its sets at start, and a set is loaded either then
or by a `load_tools` call whose answer was not an error. Some of a set's
tools may be shown before it is loaded: a small model often answers
without looking for a tool it is not shown. Every other connector tool is
left out of the list, so a call of it is answered as an unknown tool,
whatever the run's text asks.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace

from lamplighter.core.event_types import MODEL_RESPONSE, TOOL_RESULT
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import is_whole, tool_calls
from lamplighter.ports import (
    ConnectorServer,
    Event,
    ToolCallPart,
    ToolEntry,
    from_stored,
)

# A connector tool's model name is `<server>__<tool>`. No built-in tool,
# memory tool or job tool has two underscores in a row in its name.
SERVER_SEPARATOR = "__"
LOAD_TOOLS = "load_tools"


@dataclass(frozen=True, slots=True)
class GrantedSet:
    """One set a run may load: its full name, what it is for, and its granted tools.

    `name` is `<server>.<set>`. `tools` are the model names of the set's
    rows that the run is granted, sorted, never empty. `shown` are those of
    them a run lists from its first request, before the set is loaded.
    """

    name: str
    about: str
    tools: tuple[str, ...]
    shown: tuple[str, ...] = ()

    @property
    def waits(self) -> bool:
        """Say whether a tool of the set is listed only once the set is loaded."""
        return set(self.shown) != set(self.tools)


def granted_sets(servers: Sequence[ConnectorServer]) -> tuple[GrantedSet, ...]:
    """Give every set of the servers, with all its rows granted, by full name."""
    granted: list[GrantedSet] = []
    for server in servers:
        for each in server.sets:
            tools = sorted(
                row.model_name for row in server.rows if row.set_name == each.full_name
            )
            granted.append(GrantedSet(each.full_name, each.about, tuple(tools)))
    return tuple(sorted(granted, key=lambda one: one.name))


def with_shown(
    sets: Sequence[GrantedSet], names: Collection[str]
) -> tuple[GrantedSet, ...]:
    """Give the sets, each with those of its tools that are in `names` shown."""
    return tuple(
        replace(each, shown=tuple(tool for tool in each.tools if tool in names))
        for each in sets
    )


def narrowed_sets(
    sets: Sequence[GrantedSet], tools: Sequence[str]
) -> tuple[GrantedSet, ...]:
    """Give each set that holds any of `tools`, with only those of its tools.

    A run given these may call no other tool of the sets, so a job that
    names one tool of a set is not given the rest. None is shown before its
    set is loaded, since such a run loads its sets from the start.
    """
    asked = set(tools)
    narrowed = (
        GrantedSet(each.name, each.about, tuple(t for t in each.tools if t in asked))
        for each in sets
    )
    return tuple(each for each in narrowed if each.tools)


def server_of(name: str) -> str:
    """Give the server of a connector tool's name, the part before `__`."""
    return name.split(SERVER_SEPARATOR, 1)[0]


def is_connector_name(name: str) -> bool:
    """Say whether a tool name is a connector tool's."""
    return SERVER_SEPARATOR in name


def loaded_sets(preloaded: Sequence[str], events: Sequence[Event]) -> frozenset[str]:
    """Give the sets loaded in a session: those given at start, and those loaded since.

    A set is loaded by a `load_tools` call whose result is not an error.
    The events are the session's, read whole, so a set stays loaded across
    runs and compactions. A result belongs to the first call of the newest
    whole reply that has its id and no result yet, as the run's view has
    it, since two calls of one reply may share an id.
    """
    loaded = set(preloaded)
    calls: list[_Call] = []
    for event in events:
        if event.type == MODEL_RESPONSE:
            reply = from_stored(Reply, event.payload)
            # A reply that is not whole is never answered: its results
            # are the earlier whole reply's.
            if is_whole(reply):
                calls = [_Call(call.id, _set_asked(call)) for call in tool_calls(reply)]
        elif event.type == TOOL_RESULT:
            call = _unanswered(calls, str(event.payload.get("call_id")))
            if call is None:
                continue
            call.answered = True
            if call.set_name is not None and event.payload.get("is_error") is False:
                loaded.add(call.set_name)
    return frozenset(loaded)


def loaded_before_reply(
    preloaded: Sequence[str], events: Sequence[Event]
) -> frozenset[str]:
    """Give the sets that were loaded when the newest whole reply was asked for.

    Its calls are checked against the tools its request listed, so a set
    one of its calls loads lists its tools only from the next request.
    """
    for place in range(len(events) - 1, -1, -1):
        event = events[place]
        if event.type == MODEL_RESPONSE and is_whole(from_stored(Reply, event.payload)):
            return loaded_sets(preloaded, events[:place])
    return loaded_sets(preloaded, events)


@dataclass(slots=True)
class _Call:
    """A call of the newest whole reply: its id, the set it loads, if any."""

    call_id: str
    set_name: str | None
    answered: bool = False


def _set_asked(call: ToolCallPart) -> str | None:
    if call.name != LOAD_TOOLS or call.arguments is None:
        return None
    set_name = call.arguments.get("set")
    return set_name if isinstance(set_name, str) else None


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
    and each granted tool that is shown from the start or whose set is loaded.
    """
    shown = {
        tool
        for granted in sets
        for tool in (granted.tools if granted.name in loaded else granted.shown)
    }
    return tuple(
        entry
        for entry in listed
        if not is_connector_name(entry.spec.name) or entry.spec.name in shown
    )
