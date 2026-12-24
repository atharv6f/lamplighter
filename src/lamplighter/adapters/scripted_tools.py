"""Reads that run functions a test gives, and note which calls started and ended."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field

from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    ToolEntry,
    ToolResult,
    ToolSpec,
)

_SOURCE = "ToolProvider/scripted"

# The cap a scripted tool has unless a test gives another.
SCRIPTED_CAP = 30_000

type ToolRun = Callable[[JsonObject], Awaitable[ToolResult | Failure]]


@dataclass(frozen=True, slots=True)
class ScriptedTool:
    """One read: its spec, the function that answers it, and how it takes a cancel.

    A tool with `ignores_cancel` set goes on to its end when it is
    cancelled, as a badly made tool might. The other flags and
    `output_cap` go into its entry.
    """

    spec: ToolSpec
    run: ToolRun
    ignores_cancel: bool = False
    taints: bool = False
    outward: bool = False
    outside: bool = False
    output_cap: int = SCRIPTED_CAP
    beside_others: bool = False

    @property
    def entry(self) -> ToolEntry:
        """The tool's entry, always of the class "read", seen by others when outward."""
        return ToolEntry(
            self.spec,
            "read",
            self.output_cap,
            self.taints,
            self.outward,
            self.outside,
            self.outward,
            beside_others=self.beside_others,
        )


@dataclass(frozen=True, slots=True)
class ToolCallNote:
    """One call a scripted tool saw: its name and its arguments."""

    name: str
    arguments: JsonObject


@dataclass
class _Notes:
    started: list[ToolCallNote] = field(default_factory=list[ToolCallNote])
    finished: list[ToolCallNote] = field(default_factory=list[ToolCallNote])


class ScriptedTools:
    """Runs the functions a test gave, each a read. Satisfies ToolProvider.

    `started` and `finished` list the calls in the order they began and
    ended, so a test can see that a call never ran, or ran once.
    """

    def __init__(self, tools: Sequence[ScriptedTool]) -> None:
        """Take the tools, in any order."""
        self._tools = {tool.spec.name: tool for tool in tools}
        self._notes = _Notes()

    @property
    def started(self) -> tuple[ToolCallNote, ...]:
        """Every call that began, in order."""
        return tuple(self._notes.started)

    @property
    def finished(self) -> tuple[ToolCallNote, ...]:
        """Every call that ran to its end, in order."""
        return tuple(self._notes.finished)

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give every entry, sorted by name."""
        return tuple(self._tools[name].entry for name in sorted(self._tools))

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `.`: a scripted read names nothing in particular."""
        del name, arguments
        return "."

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Run the named tool's function, and note the start and the end."""
        tool = self._tools.get(name)
        if tool is None:
            return Failure(
                kind="invalid_input",
                effect="none",
                message=f"There is no tool named {name}.",
                source=_SOURCE,
            )
        note = ToolCallNote(name=name, arguments=arguments)
        self._notes.started.append(note)
        if tool.ignores_cancel:
            result = await _past_any_cancel(tool.run(arguments))
        else:
            result = await tool.run(arguments)
        self._notes.finished.append(note)
        return result

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Refuse: every scripted tool is a read."""
        del arguments
        return _not_a_change(name)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: every scripted tool is a read."""
        del arguments, plan
        return _not_a_change(name)

    async def check(self, probe: JsonObject) -> bool | None:
        """Give None: no scripted tool makes a probe."""
        del probe
        return None


def _not_a_change(name: str) -> Failure:
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"{name} is a read, so it has no plan.",
        source=_SOURCE,
    )


async def _past_any_cancel[T](work: Awaitable[T]) -> T:
    # The work runs as a task of its own, which a cancel of this one does not
    # reach. Each cancel is swallowed, which is the badly made tool's fault
    # this fake exists to show.
    task = asyncio.ensure_future(work)
    while True:
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            continue
