"""Two tool providers offered as one, each call sent to the one that lists its tool."""

from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
)


class JoinedTools:
    """The tools of both providers. Satisfies ToolProvider.

    Raises ValueError when both list a tool of the same name, since a
    call could then reach either one.
    """

    def __init__(self, first: ToolProvider, second: ToolProvider) -> None:
        """Offer the tools of `first` and of `second`."""
        self._providers = (first, second)
        self._of: dict[str, ToolProvider] = {}
        entries: list[ToolEntry] = []
        for provider in self._providers:
            for entry in provider.list_tools():
                if entry.spec.name in self._of:
                    raise ValueError(f"two providers list the tool {entry.spec.name}")
                self._of[entry.spec.name] = provider
                entries.append(entry)
        self._entries = tuple(sorted(entries, key=lambda entry: entry.spec.name))

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give every entry of both, sorted by name."""
        return self._entries

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the target from the provider that lists the tool."""
        return self._of[name].target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Run the read on the provider that lists it."""
        return await self._of[name].call(name, arguments, confirmed)

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Plan the change on the provider that lists it."""
        return await self._of[name].plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Apply the change on the provider that lists it."""
        return await self._of[name].apply(name, arguments, plan, confirmed)

    async def check(self, probe: JsonObject) -> bool | None:
        """Give the answer of the first provider that knows the probe, or None."""
        for provider in self._providers:
            found = await provider.check(probe)
            if found is not None:
                return found
        return None
