"""The tools that open an account: its own tools are added to the session's list. Pure.

Each connected account has one, named after it and saying what the account
is for. So a chat's first request holds a few dozen tokens for an account
and none of its server's own text, and a model still sees where it can look.
An account you add yourself is offered in the same way.

The core answers them itself, because an answer depends on the session:
which accounts are open, and how large the front would be with one more.
An account stays open for the rest of the session, so it is checked against
every model of every ladder, which a later run of the session may route to.
"""

from collections.abc import Sequence

from lamplighter.core.connector_grant import (
    GrantedSet,
    loaded_sets,
    offered_entries,
    open_name,
    server_opened_by,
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
# The answer names an account's tools. A server has no cap on its tools, so
# the answer of a very large one is cut as any result is; its tools are
# listed in the next request all the same.
_OUTPUT_CAP = 8_000


def run_entries(
    listed: Sequence[ToolEntry], spec: RunSpec, loaded: frozenset[str]
) -> tuple[ToolEntry, ...]:
    """Give the entries a run lists, by name, with a tool to open each closed account.

    `listed` are every tool's entries, with your descriptions in place.
    """
    shown = list(offered_entries(listed, spec.connector_sets, loaded))
    closed = {each.server for each in spec.connector_sets if each.name not in loaded}
    shown.extend(open_entry(_of(server, spec)) for server in closed)
    return tuple(sorted(shown, key=lambda entry: entry.spec.name))


def open_entry(sets: Sequence[GrantedSet]) -> ToolEntry:
    """Give the entry of the tool that opens the account these sets are of.

    It is a read that sends nothing off this Mac.
    """
    account = sets[0].account
    abouts = " ".join(each.about for each in sets)
    return ToolEntry(
        spec=ToolSpec(
            open_name(sets[0].server),
            f"Open the user's {account} account, so you can use its tools. {abouts}"
            f" Call it first when the answer may be in {account}.",
            {"type": "object", "properties": {}, "additionalProperties": False},
        ),
        action_class="read",
        output_cap=_OUTPUT_CAP,
        # An open account's tools have the server's own descriptions in every
        # request after it, and they are outside text. A refused opening taints
        # too, which errs on the safe side.
        taints=True,
        outward=False,
        outside=False,
        seen_by_others=False,
    )


def open_answer(
    server: str,
    spec: RunSpec,
    events: Sequence[Event],
    listed: Sequence[ToolEntry],
) -> ToolResult:
    """Open an account unless it is open, or the front would then be too large.

    `server` is one that `spec` grants sets of. `events` are the session's.
    The answer depends on nothing else, so a call run again after a kill
    gives the same one.
    """
    sets = _of(server, spec)
    account = sets[0].account
    names = {each.name for each in sets}
    loaded = loaded_sets(spec.connector_sets, spec.preloaded_sets, events)
    if names <= loaded:
        return ToolResult(f"{account} is already open.", False, "none")
    size = _front_tokens(spec, events, listed, loaded | names)
    refused = _too_small(spec, size)
    if refused is not None:
        model, limit = refused
        return ToolResult(
            f"Not opened: with {account} the tools and the system texts would"
            f" take about {size} tokens, and {model} can hold {limit}, which needs"
            " twice that. It can still be opened in a new chat.",
            True,
            "none",
        )
    tools = ", ".join(tool for each in sets for tool in each.tools)
    return ToolResult(f"{account} is open. Its tools: {tools}.", False, "none")


def sets_too_large(spec: RunSpec, listed: Sequence[ToolEntry]) -> dict[str, str]:
    """Give the line that says why, for each granted set its account cannot open with.

    An account is checked alone, as the first one opened in a new chat would
    be, and its sets are added one by one, by name. One that does not fit
    beside those before it is left out before any run offers it, so what is
    left always opens in a new chat. With memory on, room is kept for the
    largest index the settings allow, since a new session's index is not
    known yet and an opening counts it.
    """
    index = 0 if spec.memory is None else spec.memory.max_index_tokens
    lines: dict[str, str] = {}
    kept: dict[str, frozenset[str]] = {}
    for granted in spec.connector_sets:
        tried = kept.get(granted.server, frozenset()) | {granted.name}
        size = _front_tokens(spec, (), listed, tried) + index
        refused = _too_small(spec, size)
        if refused is None:
            kept[granted.server] = tried
        else:
            model, limit = refused
            lines[granted.name] = (
                f"The set {granted.name} is left out: with it the tools and the"
                f" system texts would take about {size} tokens, and {model} can hold"
                f" {limit}, which needs twice that."
            )
    return lines


class WithOpenings:
    """A provider's tools, with the `open_` tools answered here. A ToolProvider.

    It is made for one call, on the events read for it.
    """

    def __init__(
        self,
        tools: ToolProvider,
        spec: RunSpec,
        events: Sequence[Event],
        listed: Sequence[ToolEntry],
    ) -> None:
        """Answer the openings from `spec` and `events`, and the rest from `tools`."""
        self._tools = tools
        self._spec = spec
        self._events = tuple(events)
        self._listed = tuple(listed)

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the provider's entries and every account's `open_` tool, by name.

        It is here for the ToolProvider protocol: no run lists through it.
        A run lists from `run_entries`, with a tool only for a closed account.
        """
        servers = {each.server for each in self._spec.connector_sets}
        openings = (open_entry(_of(server, self._spec)) for server in servers)
        entries = (*self._tools.list_tools(), *openings)
        return tuple(sorted(entries, key=lambda entry: entry.spec.name))

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give what the account an `open_` tool opens is called, or the provider's."""
        server = server_opened_by(name, self._spec.connector_sets)
        if server is not None:
            return _of(server, self._spec)[0].account
        return self._tools.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Open an account, or run the provider's read."""
        server = server_opened_by(name, self._spec.connector_sets)
        if server is not None:
            return open_answer(server, self._spec, self._events, self._listed)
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


def _of(server: str, spec: RunSpec) -> list[GrantedSet]:
    return [each for each in spec.connector_sets if each.server == server]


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
