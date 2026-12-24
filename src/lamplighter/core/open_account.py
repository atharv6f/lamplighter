"""The tools that open an account: the answer describes its own tools. Pure.

Each connected account has one, named after it and saying what the account
is for. So a chat's first request holds a few dozen tokens for an account
and none of its server's own text, and a model still sees where it can look.
An account you add yourself is offered in the same way.

The tools that open an account stay listed once it is open, and its own are
never added to the list, so every request of a chat starts with the same
tools (`account_calls` says why). When a summary has taken the place of the
answer that described an account's tools, opening it again gives them again.

The core answers them itself, because an answer depends on the session:
which accounts are open, and how large the front would be with one more.
An account stays open for the rest of the session, so it is checked against
every model of every ladder, which a later run of the session may route to.
"""

from collections.abc import Sequence
from dataclasses import replace

from lamplighter.core import harness_texts
from lamplighter.core.account_calls import (
    USE_ACCOUNT_TOOL,
    USE_ENTRY,
    described_tools,
    not_an_account_s,
)
from lamplighter.core.connector_grant import (
    GrantedSet,
    is_connector_name,
    loaded_sets,
    offered_entries,
    open_name,
    server_opened_by,
)
from lamplighter.core.policy import table_decision
from lamplighter.core.prompt_front import Front
from lamplighter.core.prompt_limit import own_output, prompt_limit
from lamplighter.core.result_fit import fit
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.session_front import session_front
from lamplighter.core.token_estimate import fixed_rate, front_bytes, tokens_at
from lamplighter.core.tool_step import outside_text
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
# The answer describes an account's tools, and it is the only place that does.
# It is given only when the tools fit beside the front, so this cap, about
# 100,000 tokens, is above any answer a model of today is given.
_OUTPUT_CAP = 400_000
# What the names an account reaches may take of the answer, about 2,000 tokens.
_REACH_CHARS = 8_000


def run_entries(
    listed: Sequence[ToolEntry], spec: RunSpec, loaded: frozenset[str]
) -> tuple[ToolEntry, ...]:
    """Give the entries of the tools a run's model may call, by name.

    They are the run's own, those of each open account, and, when an account
    was not given to the run at start, the tool that opens it and the one
    that calls an open account's tools. `listed` are every tool's entries,
    with your descriptions in place.
    """
    shown = list(offered_entries(listed, spec.connector_sets, loaded))
    to_open = {
        each.server
        for each in spec.connector_sets
        if each.name not in spec.preloaded_sets
    }
    shown.extend(open_entry(_of(server, spec), listed) for server in to_open)
    if to_open:
        shown.append(USE_ENTRY)
    return tuple(sorted(shown, key=lambda entry: entry.spec.name))


def request_tools(entries: Sequence[ToolEntry], spec: RunSpec) -> tuple[ToolSpec, ...]:
    """Give the tools a request lists, of the `entries` its model may call.

    The tools of an account opened in the chat are left out: they are in the
    answer to its opening. A run given an account at start has them here.
    """
    given = {
        tool
        for each in spec.connector_sets
        if each.name in spec.preloaded_sets
        for tool in each.tools
    }
    return tuple(
        entry.spec
        for entry in entries
        if not is_connector_name(entry.spec.name) or entry.spec.name in given
    )


def open_entry(sets: Sequence[GrantedSet], listed: Sequence[ToolEntry]) -> ToolEntry:
    """Give the entry of the tool that opens the account these sets are of.

    It is a read, and one that asks the account's service when the account
    has a read that names what it reaches.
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
        # The answer holds the server's own descriptions of its tools, and
        # they are outside text. A refused opening taints too, which errs on
        # the safe side.
        taints=True,
        outward=_reach_of(sets, listed) is not None,
        outside=False,
        seen_by_others=False,
    )


def open_answer(
    server: str,
    spec: RunSpec,
    events: Sequence[Event],
    listed: Sequence[ToolEntry],
) -> ToolResult:
    """Open an account and describe its tools, unless a model has no room for them.

    `server` is one that `spec` grants sets of. `events` are the session's.
    An account that is open is described again, since a summary may have
    taken the place of the answer that described it first.
    The answer depends on nothing else, so a call run again after a kill
    gives the same one.
    """
    sets = _of(server, spec)
    account = sets[0].account
    names = {each.name for each in sets}
    loaded = loaded_sets(spec.connector_sets, spec.preloaded_sets, events)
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
    own = {tool for each in sets for tool in each.tools}
    tools = [entry.spec for entry in listed if entry.spec.name in own]
    return ToolResult(f"{account} is open. {described_tools(tools)}", False, "none")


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
        """
        servers = {each.server for each in self._spec.connector_sets}
        openings = (
            open_entry(_of(server, self._spec), self._listed) for server in servers
        )
        entries = (*self._tools.list_tools(), *openings)
        return tuple(sorted(entries, key=lambda entry: entry.spec.name))

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the account's name, the tool a call names wrongly, or the provider's."""
        server = server_opened_by(name, self._spec.connector_sets)
        if server is not None:
            return _of(server, self._spec)[0].account
        if name == USE_ACCOUNT_TOOL:
            return str(arguments["tool"])
        return self._tools.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Open an account, say what a call names wrongly, or run the read."""
        server = server_opened_by(name, self._spec.connector_sets)
        if server is not None:
            opened = open_answer(server, self._spec, self._events, self._listed)
            return opened if opened.is_error else await self._with_reach(server, opened)
        if name == USE_ACCOUNT_TOOL:
            return not_an_account_s(arguments)
        return await self._tools.call(name, arguments, confirmed)

    async def _with_reach(self, server: str, opened: ToolResult) -> ToolResult:
        """Give the answer of an opening with what the account reaches.

        The model then uses a name it was given and guesses none.
        """
        reach = _reach_of(_of(server, self._spec), self._listed)
        parts = [opened.text]
        # A rule of yours against the read holds here too.
        if (
            reach is not None
            and table_decision(reach.spec.name, "read", {}, self._spec.rules).decision
            == "allow"
        ):
            parts.append(await self._reached(server, reach))
        parts.append(harness_texts.NOT_FOUND_THERE)
        return replace(opened, text="\n\n".join(parts))

    async def _reached(self, server: str, reach: ToolEntry) -> str:
        answer = await self._tools.call(reach.spec.name, {})
        # A service that asks you something first is asked again when the
        # model calls a tool of it, where the question can be put to you.
        if not isinstance(answer, ToolResult) or answer.is_error:
            return harness_texts.REACH_UNREAD
        cut = fit(answer.text, _REACH_CHARS)
        shown = answer.text if cut is None else cut.shown
        # It is said to come from the opening: the read may be one the model
        # is not given, and a model calls a tool whose name it sees.
        told = outside_text(open_name(server), shown, None)
        return f"{harness_texts.REACH_LINE}\n{told}"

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


def _reach_of(
    sets: Sequence[GrantedSet], listed: Sequence[ToolEntry]
) -> ToolEntry | None:
    """Give the read that names what the account reaches, if it is there to call."""
    name = sets[0].reach
    return next((entry for entry in listed if entry.spec.name == name), None)


def _of(server: str, spec: RunSpec) -> list[GrantedSet]:
    return [each for each in spec.connector_sets if each.server == server]


def _front_tokens(
    spec: RunSpec,
    events: Sequence[Event],
    listed: Sequence[ToolEntry],
    loaded: frozenset[str],
) -> int:
    """Give the size of the front of the session's requests, with these sets' tools.

    An opened account's tools are in an answer and not in the front. They are
    counted all the same, as they stay in every request until a summary. The
    text that names the model is left out: it is a few dozen tokens, and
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
