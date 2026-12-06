"""The tools of a child whose tools could not be built again: none, each call fails."""

from dataclasses import dataclass

from lamplighter.ports import Failure, JsonObject, Plan, ToolEntry, ToolResult


@dataclass(frozen=True, slots=True)
class ToolsGone:
    """Lists no tool, and answers every call with why the tools are gone.

    Satisfies ToolProvider. A child is carried on with it only while a
    stop is pending, so its loop settles what it started and ends: a read
    is not started once a stop is known, and a change whose intent is
    saved is settled from the ledger, with `check` saying it cannot tell.
    """

    failure: Failure

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give no tool."""
        return ()

    def target(self, name: str, arguments: JsonObject) -> str:
        """Name the tool alone: nothing more of the call can be read."""
        del arguments
        return name

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Give why the tools are gone."""
        del name, arguments
        return self.failure

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Give why the tools are gone."""
        del name, arguments
        return self.failure

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Give why the tools are gone, and change nothing."""
        del name, arguments, plan
        return self.failure

    async def check(self, probe: JsonObject) -> bool | None:
        """Say it cannot tell whether a change is in place."""
        del probe
        return None
