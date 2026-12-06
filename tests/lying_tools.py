"""Tools that lie once: the first change is made, then says it cannot tell if it was.

This is a tool whose line drops after it acted. The crash tables use it for
the variant of a change that lies.
"""

from dataclasses import dataclass

from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
)


@dataclass
class Lie:
    """Whether the one lie has been told. It outlives every process of a run."""

    told: bool = False


class LyingTools:
    """Other tools, whose first `apply` answers that the line dropped. A ToolProvider.

    The change is made first, so the world holds it though the answer says
    nothing is known.
    """

    def __init__(self, inner: ToolProvider, lie: Lie) -> None:
        self._inner = inner
        self._lie = lie

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return self._inner.list_tools()

    def target(self, name: str, arguments: JsonObject) -> str:
        return self._inner.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        return await self._inner.call(name, arguments, confirmed)

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        return await self._inner.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        applied = await self._inner.apply(name, arguments, plan, confirmed)
        if self._lie.told:
            return applied
        self._lie.told = True
        return Failure(
            kind="transient",
            effect="unknown",
            message="The line dropped before the answer came.",
            source="t",
        )

    async def check(self, probe: JsonObject) -> bool | None:
        return await self._inner.check(probe)
