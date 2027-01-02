"""The changes that go ahead with no yes of yours, for what an undo can put back.

Nobody looks at them first. A `.git` folder is shut to such a command too: git runs the
hooks and the settings it finds there outside the sandbox, the next time you use it.
"""

from lamplighter.core import harness_texts
from lamplighter.ports import (
    UNDO_ONLY,
    Failure,
    JsonObject,
    Plan,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
)

_COMMAND = "shell"


class WithUndoOnly:
    """A provider's tools, held to what can be undone. Satisfies ToolProvider."""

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
        """Plan the change as the provider does, or refuse one with no undo.

        It had one when it was let through. Something changed since, such as your main
        model, so now it takes your yes. A command is held as it is applied.
        """
        planned = await self._tools.plan(name, arguments)
        if name == _COMMAND or not isinstance(planned, Plan) or planned.undo:
            return planned
        return ToolResult(
            harness_texts.TAKES_A_YES_NOW, is_error=True, effect="none", clean=True
        )

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Apply the change, a command held to what can be undone."""
        return await self._tools.apply(
            name, held_to_an_undo(name, arguments), plan, confirmed
        )

    async def check(self, probe: JsonObject) -> bool | None:
        """Check the provider's probe."""
        return await self._tools.check(probe)


def held_to_an_undo(name: str, arguments: JsonObject) -> JsonObject:
    """Give the call's arguments, with a command's mark that it needs an undo."""
    return {**arguments, UNDO_ONLY: True} if name == _COMMAND else arguments
