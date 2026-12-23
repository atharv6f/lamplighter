"""Which connector tools a run lists: the loaded sets', and a short form of others.

Pure. A run is given its sets at start, and a set is loaded then, by a
`load_tools` call whose answer was not an error, or by the first call of
one of its tools. Before that a set's tools may be listed in their short
form: a small model often answers without looking for a tool it is not
shown. Every other connector tool is left out of the list, so a call of it
is answered as an unknown tool, whatever the run's text asks.
"""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace

from lamplighter.core.event_types import MODEL_RESPONSE, TOOL_RESULT
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import is_whole, tool_calls
from lamplighter.ports import (
    ConnectorServer,
    Event,
    ToolCallPart,
    ToolEntry,
    ToolSpec,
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
    rows that the run is granted, sorted, never empty. `briefs` are the
    short forms of those that are listed before the set is loaded.
    """

    name: str
    about: str
    tools: tuple[str, ...]
    briefs: tuple[ToolSpec, ...] = ()

    @property
    def waits(self) -> bool:
        """Say whether a tool of the set is listed only once the set is loaded."""
        return len(self.briefs) < len(self.tools)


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


def with_briefs(
    sets: Sequence[GrantedSet], briefs: Mapping[str, ToolSpec]
) -> tuple[GrantedSet, ...]:
    """Give the sets, each with the short forms of its tools that are in `briefs`."""
    return tuple(
        replace(each, briefs=tuple(briefs[t] for t in each.tools if t in briefs))
        for each in sets
    )


def narrowed_sets(
    sets: Sequence[GrantedSet], tools: Sequence[str]
) -> tuple[GrantedSet, ...]:
    """Give each set that holds any of `tools`, with only those of its tools.

    A run given these may call no other tool of the sets, so a job that
    names one tool of a set is not given the rest. None has a short form,
    since such a run loads its sets from the start.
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
    """Give the sets given at start, and those `load_tools` loaded in the session.

    It loads a set when its result is not an error. The events are the
    session's, read whole, so a set stays loaded across runs and
    compactions.
    """
    loaded = set(preloaded)
    for call, result in _answered(events):
        set_name = _set_asked(call)
        if set_name is not None and result.payload.get("is_error") is False:
            loaded.add(set_name)
    return frozenset(loaded)


def used_tools(events: Sequence[Event]) -> tuple[str, ...]:
    """Give the connector tools that ran in a session, in the order of their first call.

    One ran when its result is marked tainted, which a call answered by the
    harness alone is not. So whatever is listed because a tool was used
    comes after a mark that outside text is in the session.
    """
    used = (
        call.name
        for call, result in _answered(events)
        if is_connector_name(call.name) and result.payload.get("tainted") is True
    )
    return tuple(dict.fromkeys(used))


def _answered(events: Sequence[Event]) -> Iterator[tuple[ToolCallPart, Event]]:
    """Give each call of a session that has a result, with the result.

    A result belongs to the first call of the newest whole reply that has
    its id and no result yet, as the run's view has it, since two calls of
    one reply may share an id.
    """
    waiting: list[ToolCallPart] = []
    for event in events:
        if event.type == MODEL_RESPONSE:
            reply = from_stored(Reply, event.payload)
            # A reply that is not whole is never answered: its results
            # are the earlier whole reply's.
            if is_whole(reply):
                waiting = list(tool_calls(reply))
        elif event.type == TOOL_RESULT:
            call_id = event.payload.get("call_id")
            place = next((n for n, c in enumerate(waiting) if c.id == call_id), None)
            if place is not None:
                yield waiting.pop(place), event


def before_reply(events: Sequence[Event]) -> Sequence[Event]:
    """Give the events there were when the newest whole reply was asked for.

    Its calls are checked against the tools its request listed, so a set
    one of its calls loads lists its tools only from the next request.
    """
    for place in range(len(events) - 1, -1, -1):
        event = events[place]
        if event.type == MODEL_RESPONSE and is_whole(from_stored(Reply, event.payload)):
            return events[:place]
    return events


def _set_asked(call: ToolCallPart) -> str | None:
    if call.name != LOAD_TOOLS or call.arguments is None:
        return None
    set_name = call.arguments.get("set")
    return set_name if isinstance(set_name, str) else None


def offered_entries(
    listed: Sequence[ToolEntry],
    sets: Sequence[GrantedSet],
    loaded: frozenset[str],
) -> tuple[ToolEntry, ...]:
    """Give the entries a run lists: every one that is not a connector tool's,
    each tool of a loaded set, and the short form of others that have one.
    """
    whole = {tool for each in sets if each.name in loaded for tool in each.tools}
    briefs = {
        brief.name: brief
        for each in sets
        if each.name not in loaded
        for brief in each.briefs
    }
    offered: list[ToolEntry] = []
    for entry in listed:
        name = entry.spec.name
        if name in briefs:
            offered.append(replace(entry, spec=briefs[name]))
        elif not is_connector_name(name) or name in whole:
            offered.append(entry)
    return tuple(offered)
