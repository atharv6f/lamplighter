"""The commands of a run that no yes of yours was for but the one you gave its job.

Git runs the hooks and the settings it finds in a `.git` folder outside the sandbox,
the next time you use it there, and an undo leaves that folder alone. So these
commands may write in no `.git`.
"""

from lamplighter.ports import (
    GIT_SHUT,
    Failure,
    JsonObject,
    Plan,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
)

_COMMAND = "shell"


class WithGitShut:
    """A provider's tools, with every `.git` shut to its commands. A ToolProvider."""

    def __init__(self, tools: ToolProvider) -> None:
        """Offer the tools of `tools`."""
        self._tools = tools

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the provider's entries."""
        return self._tools.list_tools()

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the provider's target."""
        return self._tools.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Run the read as the provider does: none of them writes."""
        return await self._tools.call(name, arguments, confirmed)

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Plan the change as the provider does."""
        return await self._tools.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Apply the change, a command with every `.git` shut."""
        if name == _COMMAND:
            arguments = {**arguments, GIT_SHUT: True}
        return await self._tools.apply(name, arguments, plan, confirmed)

    async def check(self, probe: JsonObject) -> bool | None:
        """Check the provider's probe."""
        return await self._tools.check(probe)
