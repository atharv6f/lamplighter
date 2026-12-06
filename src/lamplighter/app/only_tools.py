"""One tool provider offered with only some of its tools, for a sub-run's child."""

from collections.abc import Iterable

from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
)

_SOURCE = "OnlyTools"


class OnlyTools:
    """The tools of a provider that have one of the given names. Satisfies ToolProvider.

    A child of a sub-run is given only its kind's tools. The loop runs a
    call only for a tool it lists, so a name outside the list never
    reaches the provider; a call that does anyway is refused here, as a
    second wall.
    """

    def __init__(self, provider: ToolProvider, names: Iterable[str]) -> None:
        """Offer the tools of `provider` named in `names`, and no other."""
        self._provider = provider
        self._names = frozenset(names)
        self._entries = tuple(
            entry for entry in provider.list_tools() if entry.spec.name in self._names
        )

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the entries of the named tools, in the provider's order."""
        return self._entries

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the target as the provider gives it."""
        return self._provider.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Run the read on the provider, when the tool is one of the named."""
        if name not in self._names:
            return _not_offered(name)
        return await self._provider.call(name, arguments, confirmed)

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Plan the change on the provider, when the tool is one of the named."""
        if name not in self._names:
            return _not_offered(name)
        return await self._provider.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Apply the change on the provider, when the tool is one of the named."""
        if name not in self._names:
            return _not_offered(name)
        return await self._provider.apply(name, arguments, plan, confirmed)

    async def check(self, probe: JsonObject) -> bool | None:
        """Give the provider's answer to the probe."""
        return await self._provider.check(probe)


def _not_offered(name: str) -> Failure:
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"The tool {name} is not offered here.",
        source=_SOURCE,
    )
