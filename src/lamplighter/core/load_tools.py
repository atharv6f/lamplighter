"""Which sets of connector tools a session has loaded, and load_tools, which loads one.

Pure. `load_tools` is the one tool the core answers itself, because its
answer depends on the session: which sets are loaded, and how large the
front would be with one more. A set stays loaded for the rest of the
session, so it is checked against every model of every ladder, which a
later run of the session may route to.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace

from lamplighter.core.connector_grant import (
    LOAD_TOOLS,
    GrantedSet,
    loaded_sets,
    offered_entries,
    server_of,
    used_tools,
    with_briefs,
)
from lamplighter.core.prompt_front import Front
from lamplighter.core.prompt_limit import own_output, prompt_limit
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.session_front import session_front
from lamplighter.core.token_estimate import fixed_rate, front_bytes, tokens_at
from lamplighter.ports import (
    Event,
    Failure,
    JsonObject,
    Plan,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
    ToolSpec,
)

# A model's prompt limit must be at least twice the front, so the history has
# as much room as the front or more. The settings check asks the same of the
# front at start. More than twice would refuse a window of 32,768 tokens, and
# that is what a Mac with less memory can run and what many servers offer.
FRONTS_PER_LIMIT = 2
# The answer names a set's tools. A set has no cap on its rows, so the
# answer of a very large one is cut as any result is; its tools are listed
# in the next request all the same.
_OUTPUT_CAP = 8_000
_ABOUT = (
    "Load one set of connector tools, so you can call them. A set stays"
    " loaded for the rest of this chat. Load only a set the task needs. The"
    " sets:"
)


def run_entries(
    listed: Sequence[ToolEntry], spec: RunSpec, loaded: frozenset[str]
) -> tuple[ToolEntry, ...]:
    """Give the entries a run lists, by name, with `load_tools` while a set is left.

    `listed` are every tool's entries, with your descriptions in place.
    """
    shown = list(offered_entries(listed, spec.connector_sets, loaded))
    if any(one.waits and one.name not in loaded for one in spec.connector_sets):
        shown.append(load_tools_entry(spec.connector_sets))
    return tuple(sorted(shown, key=lambda entry: entry.spec.name))


def loaded_now(
    spec: RunSpec, events: Sequence[Event], listed: Sequence[ToolEntry]
) -> frozenset[str]:
    """Give the sets loaded in a session, those loaded by a use of a tool included.

    A tool listed in its short form loads its set as it runs, so the model
    has the whole text of the account's tools for its next call. A set there
    is no room for stays as it was: the short forms go on working.
    """
    loaded = loaded_sets(spec.preloaded_sets, events)
    set_of = {tool: each.name for each in spec.connector_sets for tool in each.tools}
    for tool in used_tools(events):
        name = set_of.get(tool)
        # A run of other settings may have used a tool this one is not granted.
        if name is None or name in loaded:
            continue
        size = _front_tokens(spec, events, listed, loaded | {name})
        if _too_small(spec, size) is None:
            loaded |= {name}
    return loaded


def load_tools_entry(sets: Sequence[GrantedSet]) -> ToolEntry:
    """Give the entry of `load_tools`: a read that sends nothing off this Mac.

    A set whose every tool has a short form is left out: the first call of
    one loads it.
    """
    waiting = [granted for granted in sets if granted.waits]
    lines = [
        f"- {granted.name}: {granted.about} ({len(granted.tools)} tools)"
        for granted in waiting
    ]
    schema: JsonObject = {
        "type": "object",
        "properties": {
            "set": {"type": "string", "enum": [granted.name for granted in waiting]}
        },
        "required": ["set"],
        "additionalProperties": False,
    }
    return ToolEntry(
        spec=ToolSpec(LOAD_TOOLS, "\n".join([_ABOUT, *lines]), schema),
        action_class="read",
        output_cap=_OUTPUT_CAP,
        # A load puts the server's own tool descriptions in every request
        # after it, and they are outside text. A refused load taints too,
        # which errs on the safe side.
        taints=True,
        outward=False,
        outside=False,
        seen_by_others=False,
    )


def load_answer(
    set_name: str,
    spec: RunSpec,
    events: Sequence[Event],
    listed: Sequence[ToolEntry],
) -> ToolResult:
    """Load a set unless it is loaded already, or the front would then be too large.

    `set_name` is one of the run's granted sets: the argument check holds
    it to the schema's list. `events` are the session's. The answer
    depends on nothing else, so a call run again after a kill gives the
    same one.
    """
    loaded = loaded_now(spec, events, listed)
    if set_name in loaded:
        return ToolResult(f"{set_name} is already loaded.", False, "none")
    granted = next((one for one in spec.connector_sets if one.name == set_name), None)
    if granted is None:
        # Only a call cut off by a kill, run again under settings that no
        # longer grant the set, can name one.
        return ToolResult(f"{set_name} is not a set of this chat.", True, "none")
    size = _front_tokens(spec, events, listed, loaded | {set_name})
    refused = _too_small(spec, size)
    if refused is not None:
        model, limit = refused
        return ToolResult(
            f"Not loaded: with {set_name} the tools and the system texts would"
            f" take about {size} tokens, and {model} can hold {limit}, which needs"
            " twice that. A smaller set may still load here, and this one"
            " in a new chat.",
            True,
            "none",
        )
    return ToolResult(f"Loaded {set_name}: {', '.join(granted.tools)}.", False, "none")


def sets_too_large(spec: RunSpec, listed: Sequence[ToolEntry]) -> dict[str, str]:
    """Give the line that says why, for each granted set that could not load at all.

    A set is checked alone, as the first load of a new chat would be, so a
    set that could never load is left out before any run offers it. With
    memory on, room is kept for the largest index the settings allow, since
    a new session's index is not known yet and a load counts it.
    """
    lines: dict[str, str] = {}
    for granted in spec.connector_sets:
        size = _largest_front(spec, listed, granted.name)
        refused = _too_small(spec, size)
        if refused is not None:
            model, limit = refused
            lines[granted.name] = (
                f"The set {granted.name} is left out: with it the tools and the"
                f" system texts would take about {size} tokens, and {model} can hold"
                f" {limit}, which needs twice that."
            )
    return lines


def with_briefs_fitted(spec: RunSpec, listed: Sequence[ToolEntry]) -> RunSpec:
    """Keep each server's short forms only while every set could still load.

    The servers are taken by name. One whose short forms take too much room
    keeps none, and each of its sets waits for `load_tools`. So no set that
    could load is lost to the short forms, however many accounts there are.
    """
    asked = {each.name: each for one in spec.connector_sets for each in one.briefs}
    kept: dict[str, ToolSpec] = {}
    for server in sorted({server_of(name) for name in asked}):
        tried = kept | {n: each for n, each in asked.items() if server_of(n) == server}
        if not sets_too_large(_with_briefs(spec, tried), listed):
            kept = tried
    return _with_briefs(spec, kept)


def _with_briefs(spec: RunSpec, briefs: Mapping[str, ToolSpec]) -> RunSpec:
    return replace(spec, connector_sets=with_briefs(spec.connector_sets, briefs))


class WithLoadTools:
    """A provider's tools, with `load_tools` answered from the session. A ToolProvider.

    It is made for one call of `load_tools`, on the events read for it.
    """

    def __init__(
        self,
        tools: ToolProvider,
        spec: RunSpec,
        events: Sequence[Event],
        listed: Sequence[ToolEntry],
    ) -> None:
        """Answer `load_tools` from `spec` and `events`, and the rest from `tools`."""
        self._tools = tools
        self._spec = spec
        self._events = tuple(events)
        self._listed = tuple(listed)

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the provider's entries and that of `load_tools`, sorted by name.

        It is here for the ToolProvider protocol: no run lists through it.
        A run lists from `run_entries`, with `load_tools` only while a set
        is left to load.
        """
        entries = (
            *self._tools.list_tools(),
            load_tools_entry(self._spec.connector_sets),
        )
        return tuple(sorted(entries, key=lambda entry: entry.spec.name))

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `load_tools/<set>`, or the provider's target."""
        if name == LOAD_TOOLS:
            return f"{LOAD_TOOLS}/{arguments['set']}"
        return self._tools.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Answer `load_tools`, or run the provider's read."""
        if name == LOAD_TOOLS:
            set_name = arguments["set"]
            assert isinstance(set_name, str), "the argument check holds it to the list"
            return load_answer(set_name, self._spec, self._events, self._listed)
        return await self._tools.call(name, arguments, confirmed)

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Plan the provider's change."""
        return await self._tools.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Apply the provider's change."""
        return await self._tools.apply(name, arguments, plan, confirmed)

    async def check(self, probe: JsonObject) -> bool | None:
        """Check the provider's probe."""
        return await self._tools.check(probe)


def _largest_front(spec: RunSpec, listed: Sequence[ToolEntry], set_name: str) -> int:
    """Give the size of a new session's front with the set, and a full index."""
    index = 0 if spec.memory is None else spec.memory.max_index_tokens
    return _front_tokens(spec, (), listed, frozenset({set_name})) + index


def _front_tokens(
    spec: RunSpec,
    events: Sequence[Event],
    listed: Sequence[ToolEntry],
    loaded: frozenset[str],
) -> int:
    """Give the size of the front a request of the session sends with these sets.

    The text that names the model is left out: it is a few dozen tokens, and
    the limit it is held to is twice the front.
    """
    after = run_entries(listed, spec, loaded)
    front = Front(tuple(entry.spec for entry in after), spec.system_texts)
    if spec.memory is not None:
        front = session_front(front, events)
    return tokens_at(
        fixed_rate(spec.context.estimate_bytes_per_token),
        front_bytes(front.tools, front.system),
    )


def _too_small(spec: RunSpec, front_tokens: int) -> tuple[str, int] | None:
    """Give the first model of any ladder, by name, whose limit is under two fronts."""
    on_ladders = sorted({name for route in spec.routes for name in route.models})
    for name in on_ladders:
        profile = spec.model(name).profile
        output = own_output(profile, spec.model_max_output)
        limit = prompt_limit(profile.window, output, spec.context.max_prompt_tokens)
        if limit < FRONTS_PER_LIMIT * front_tokens:
            return name, limit
    return None
