"""The tools of a run kept on this Mac, which may load every skill of yours."""

from collections.abc import Sequence

from lamplighter.adapters.builtin_tools import LoadableSkill, loaded_skill
from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
)

_LOAD_SKILL = "load_skill"


class SkillsHere:
    """The tools of a provider, with `load_skill` serving the skills kept here too.

    Satisfies ToolProvider. The provider's own `load_skill` serves only what every
    model may read, so a run that is given no such tools never reads the rest.
    """

    def __init__(self, provider: ToolProvider, skills: Sequence[LoadableSkill]) -> None:
        """Serve `skills`, and pass every other call on to `provider`."""
        self._provider = provider
        self._skills = skills

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the provider's entries."""
        return self._provider.list_tools()

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the target as the provider gives it."""
        return self._provider.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Load the skill from those kept here, or run the provider's read."""
        if name == _LOAD_SKILL:
            return loaded_skill(self._skills, arguments)
        return await self._provider.call(name, arguments, confirmed)

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Plan the change on the provider."""
        return await self._provider.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Apply the change on the provider."""
        return await self._provider.apply(name, arguments, plan, confirmed)

    async def check(self, probe: JsonObject) -> bool | None:
        """Give the provider's answer to the probe."""
        return await self._provider.check(probe)
